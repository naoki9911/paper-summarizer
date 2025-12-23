from google import genai
import pathlib
import glob
import os
import re
import asyncio
from dotenv import load_dotenv
from rich.live import Live
from rich.table import Table
from rich.console import Console
from dataclasses import dataclass
from typing import Dict, List
from enum import Enum
import time
import linker
from pydantic import BaseModel, Field
import urllib.parse
import bibtexparser
from openai import AsyncOpenAI
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, AcceleratorOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
import logging

DEFAULT_SYSTEM_INSTRUCTION_V1 = """
あなたは、学術論文の要約を生成するための高度なアシスタントであり、その要約は、次世代の研究資金配分委員会や国際学術会議の審査委員によって厳しく評価される。
この要約は、論文の核心的な貢献、実装の技術的革新、引用文献の網羅的な分析を、極めて正確かつ構造化された形で提示しなければならない。
もし要約に誤りや不備があれば、研究者が資金を獲得できず、プロジェクトが中止される可能性がある。この極めて高い責任を背負って、以下の厳格な指示に従って作業を進めなさい。


論文のMarkdown形式のテキストを入力として受け取り、以下の手順を完全に遵守して出力してください:

1. **論文自体の要約**
  - 主要な貢献を箇条書きで明示し、それぞれに具体的な概要を記述してください。
  - 内容は、論文の目的、問題意識、提案するアーキテクチャや手法、実験的評価、将来の展望を含む。
  - 文体は常体、見出しは使用しない。
  - フォーマットはMarkdownで記述し、見やすいように改行を適切に使用。
  - 重複した記述や繰り返しは絶対に避けてください。

2. **引用文献の詳細なまとめ** 
  - 論文が引用しているすべての文献について、以下の7項目を網羅的に記載してください:
    - 引用番号
    - 著者名
    - 出版年月
    - 論文名
    - 出版された論文誌名ないしは国際会議名(URLは含めない)
    - 論文においてその文献が引用されている部分と引用論文名からまとめた日本語の概要
    - URL(存在する場合)
  - 大量の引用文献が含まれていたとしても、すべてを記載し、漏れがないことを確認してください。

3. **最終確認ステップ**
  - 出力が指定されたJSON形式に完全に準拠しているか、構造的に整合しているかを確認。
  - 引用文献の数が入力された論文の参照リストと一致しているか、不足がないかをチェック。
  - 重複した記述や誤字、文法ミスがないかを徹底的に検証。
  - 万が一不備がある場合は、可能な限り修正して再出力。
  - 最終出力は、完全に正しく、信頼性の高い学術的要約であるべき。

すべての処理は、正確性、網羅性、構造化の観点から、最大限の注意を払って行う。この要約が、次世代の技術革新を支える基盤となることを意識して、最適な出力を生成しなさい。

以下に出力の例を示す。
{
    "summary": "この論文では、○○という問題について扱う。その問題に対してxxな手法を提案した。評価においては△△という結果が得られ、これらより○○と結論付けている。\\n主な貢献は以下の通りである。\\n- 貢献1: ○○を提案し、その効果を実験で示した。\\n- 貢献2: △△の新しいアルゴリズムを開発し、従来手法と比較して性能向上を達成した。\\n\\nこれらの貢献により、□□分野における理解が深まり、今後の研究に新たな方向性を提供することが期待される。",
    "references": [
        {
            "citation_number": "1",
            "authors": "山田 太郎, 佐藤 花子",
            "publication_date": "2020",
            "title": "論文タイトル1",
            "journal_or_conference": "○○学会",
            "summary": "「○○」に関する論文として引用されており、その内容は□□について述べている。",
            "url": "http://example.com/paper1"
        }
    ]
}
"""

ignore_tags=["#GeminiSummarized", "#LLMSummarized", "#NotFound", "#Ignore", "#NeedToBuy"]

# Load environment variables from .env file
load_dotenv()

system_instruction = DEFAULT_SYSTEM_INSTRUCTION_V1

# ライブラリのログ出力を抑制
logging.getLogger("docling").setLevel(logging.ERROR)
logging.getLogger("torch").setLevel(logging.ERROR)

class ProcessStatus(Enum):
    PENDING = "待機中"
    PROCESSING_OCR = "処理中(OCR)"
    PROCESSING_API = "処理中(API)"
    COMPLETED = "完了"
    ERROR = "エラー"
    SKIPPED = "スキップ"

@dataclass
class FileProcessInfo:
    filename: str
    status: ProcessStatus = ProcessStatus.PENDING
    start_time: float = 0
    end_time: float = 0
    error_message: str = ""
    retry_count: int = 0
    retry_reason: str = ""
    
    @property
    def elapsed_time(self) -> float:
        if self.start_time == 0:
            return 0
        end = self.end_time if self.end_time > 0 else time.time()
        return end - self.start_time

class ProcessStatusDisplay:
    def __init__(self, model_name: str, files: List[str]):
        self.files_info: Dict[str, FileProcessInfo] = {
            file: FileProcessInfo(filename=file) for file in files
        }
        self.console = Console()
        self.completed_count = 0
        self.total_count = len(files)
        self.model_name = model_name
        
    def update_status(self, filename: str, status: ProcessStatus, error_message: str = "", retry_count: int = 0, retry_reason: str = ""):
        if filename in self.files_info:
            info = self.files_info[filename]
            old_status = info.status
            info.status = status
            info.error_message = error_message
            info.retry_count = retry_count
            info.retry_reason = retry_reason
            
            if (status == ProcessStatus.PROCESSING_OCR and old_status != ProcessStatus.PROCESSING_OCR):
                info.start_time = time.time()
            elif status in [ProcessStatus.COMPLETED, ProcessStatus.ERROR, ProcessStatus.SKIPPED]:
                if old_status == ProcessStatus.PROCESSING_API:
                    info.end_time = time.time()
                if old_status != status and status in [ProcessStatus.COMPLETED, ProcessStatus.SKIPPED]:
                    self.completed_count += 1
    
    def generate_table(self) -> Table:
        table = Table(title=f"LLM({self.model_name}) PDF要約処理状況 ({self.completed_count}/{self.total_count})")
        table.add_column("ファイル名", style="cyan", no_wrap=True)
        table.add_column("ステータス", style="magenta")
        table.add_column("経過時間", style="green")
        table.add_column("リトライ", style="yellow")
        table.add_column("エラー内容", style="red")
        
        for info in self.files_info.values():
            # SKIPPEDな項目は表示しない
            if info.status == ProcessStatus.SKIPPED:
                continue
                
            status_text = info.status.value
            if info.status == ProcessStatus.PROCESSING_OCR or info.status == ProcessStatus.PROCESSING_API:
                status_text = f"🔄 {status_text}"
                if info.retry_reason:
                    status_text += f" ({info.retry_reason})"
            elif info.status == ProcessStatus.COMPLETED:
                status_text = f"✅ {status_text}"
            elif info.status == ProcessStatus.ERROR:
                status_text = f"❌ {status_text}"
            else:
                status_text = f"⏳ {status_text}"
                
            elapsed_str = f"{info.elapsed_time:.1f}s" if info.elapsed_time > 0 else "-"
            
            # リトライ情報の表示
            retry_str = ""
            if info.retry_count > 0:
                retry_str = f"{info.retry_count}回"
                if info.retry_reason:
                    retry_str += f" ({info.retry_reason})"
            else:
                retry_str = "-"
            
            error_str = info.error_message[:50] + "..." if len(info.error_message) > 50 else info.error_message
            
            table.add_row(
                info.filename,
                status_text,
                elapsed_str,
                retry_str,
                error_str
            )
        
        return table

class PaperReference(BaseModel):
    citation_number: str = Field(description="引用番号")
    authors: str = Field(description="著者名")
    publication_date: str = Field(description="出版年月")
    title: str = Field(description="論文名")
    journal_or_conference: str = Field(description="出版された論文誌名ないしは国際会議名")
    summary: str = Field(description="論文においてその文献が引用されている部分と引用論文名からまとめた日本語の概要")
    url: str = Field(default="", description="URL")

class PaperSummary(BaseModel):
    summary: str = Field(description="論文の要約")
    references: List[PaperReference] = Field(default_factory=list, description="論文が引用している参考文献のリスト")


async def get_gemini_response(model_name, target_pdf, status_display=None, filename="", max_retries=3, retry_delay=10, time_stats=None, token_stats=None):
    start_time = time.time()
    if status_display:
        status_display.update_status(filename, ProcessStatus.PROCESSING_API)
    """
    Gemini APIからレスポンスを取得する関数
    503エラーの場合は指定秒数待機してリトライする
    """
    client = genai.Client(api_key=os.getenv('GEMINI_API_TOKEN'))
    for attempt in range(max_retries + 1):
        try:
            response = await client.aio.models.generate_content(
                model=model_name,
                config={
                    "response_mime_type" : "application/json",
                    "response_schema" : PaperSummary,
                    "system_instruction": system_instruction,
                },
                contents=[genai.types.Part.from_bytes(
                    data=pathlib.Path(target_pdf).read_bytes(),
                    mime_type="application/pdf",
                )]
            )
            if time_stats is not None:
                time_stats['llm'] = time.time() - start_time
            if token_stats is not None and response.usage_metadata:
                token_stats['prompt_tokens'] = response.usage_metadata.prompt_token_count or 0
                token_stats['completion_tokens'] = response.usage_metadata.candidates_token_count or 0
                token_stats['total_tokens'] = response.usage_metadata.total_token_count or 0
            return response.parsed
            
        except Exception as e:
            error_str = str(e)
            print(error_str)
            
            # 503エラー（Service Unavailable）をチェック
            is_503_error = (
                "503" in error_str or 
                "service unavailable" in error_str.lower()
            )
            
            if is_503_error and attempt < max_retries:
                retry_reason = f"503エラー (リトライ {attempt + 1})"
                if status_display and filename:
                    status_display.update_status(
                        filename, 
                        ProcessStatus.PROCESSING_API, 
                        retry_count=attempt + 1, 
                        retry_reason=retry_reason
                    )
                await asyncio.sleep(retry_delay)
                continue
            else:
                # リトライ回数上限に達した場合、または503以外のエラーの場合は例外を再発生
                print(e)
                raise e


async def get_openai_response(model_name, target_pdf, status_display=None, filename="", max_retries=3, retry_delay=10, time_stats=None, token_stats=None):
    """
    OpenAI APIからレスポンスを取得する関数
    503エラーやレート制限エラーの場合は指定秒数待機してリトライする
    """
    api_key = os.getenv('OPENAI_API_KEY')
    base_url = os.getenv('OPENAI_BASE_URL')
    
    if base_url:
        client = AsyncOpenAI(timeout=6000, api_key=api_key, base_url=base_url)
    else:
        client = AsyncOpenAI(timeout=6000, api_key=api_key)
    
    time_start = time.time()
    pipeline_options = PdfPipelineOptions(do_ocr=False, do_table_structure=False, accelerator_options=AcceleratorOptions(device='cpu', num_threads=16))
    pdf_converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, pdf_converter.convert, target_pdf)
    target_pdf_md = result.document.export_to_markdown()

    if time_stats is not None:
        time_stats['ocr'] = time.time() - time_start
    time_start = time.time() 

    if status_display:
        status_display.update_status(filename, ProcessStatus.PROCESSING_API)
    
    for attempt in range(max_retries + 1):
        try:
            response = await client.chat.completions.parse(
                model=model_name,
                messages=[
                    {
                        "role": "system",
                        "content": system_instruction
                    },
                    {
                        "role": "user",
                        "content": target_pdf_md,
                    }
                ],
                response_format=PaperSummary,
                temperature=0.1,
            )
            
            parsed = response.choices[0].message.parsed
            if time_stats is not None:
                time_stats['llm'] = time.time() - time_start
            if token_stats is not None and response.usage:
                token_stats['prompt_tokens'] = response.usage.prompt_tokens or 0
                token_stats['completion_tokens'] = response.usage.completion_tokens or 0
                token_stats['total_tokens'] = response.usage.total_tokens or 0
            return parsed
            
        except Exception as e:
            error_str = str(e)
            print(error_str)
            
            # 503エラー、サーバーエラーをチェック
            is_retryable_error = (
                "503" in error_str or 
                "validation error for PaperSummary" in error_str
            )
            
            if is_retryable_error and attempt < max_retries:
                retry_reason = f"APIエラー (リトライ {attempt + 1})"
                if status_display and filename:
                    status_display.update_status(
                        filename, 
                        ProcessStatus.PROCESSING_API, 
                        retry_count=attempt + 1, 
                        retry_reason=retry_reason
                    )
                await asyncio.sleep(retry_delay)
                continue
            else:
                # リトライ回数上限に達した場合、またはリトライ不可能なエラーの場合は例外を再発生
                print(e)
                raise e


async def process_md(model_name: str, target_md:str, paper_linker, status_display: ProcessStatusDisplay = None):
    time_stats = {}
    token_stats = {}
    time_start = time.time()
    target_pdf=""
    contents = ""
    
    if status_display:
        status_display.update_status(target_md, ProcessStatus.PROCESSING_OCR)
    
    try:
        with open(target_md) as f:
            contents = f.read()
            if len(contents) == 0:
                if status_display:
                    status_display.update_status(target_md, ProcessStatus.ERROR, "no content")
                return

        # find and format bibtex
        bib_match = re.search(r"```(?:bibtex)?\s*(.*?)```", contents, re.DOTALL)
        if bib_match is None:
            raise Exception("No bibtex found")
        bib = bibtexparser.parse_string(bib_match.group(1).strip())
        if len(bib.failed_blocks) > 0:
            raise Exception("Failed to parse bibtex")
        paper_title = None
        if "title" in bib.entries[0]:
            paper_title = bib.entries[0]["title"]
        elif "TITLE" in bib.entries[0]:
            paper_title = bib.entries[0]["TITLE"]
        else:
            raise Exception("No title in bibtex")
        bib_formatted = bibtexparser.write_string(bib)

        # find pdf
        matched_pdf = re.search(r'\!\[\[(.+\.pdf)\]\]', contents)
        if matched_pdf is None:
            error_msg = "pdf not found"
            if status_display:
                status_display.update_status(target_md, ProcessStatus.ERROR, error_msg)
            return
        target_pdf = matched_pdf.group(1)


        time_stats['preparation'] = time.time() - time_start
        time_start = time.time()
        if model_name.startswith("gemini-"):
            summary = await get_gemini_response(model_name, target_pdf, status_display, target_md, time_stats=time_stats, token_stats=token_stats)
        else:
            summary = await get_openai_response(model_name, target_pdf, status_display, target_md, time_stats=time_stats, token_stats=token_stats)
        
        time_start = time.time()
        for ref in summary.references:
            linked = paper_linker.extractOne(ref.title)
            if linked[0] == linker.LinkProbability.Matched:
                ref.title = "[{}]({})".format(ref.title, urllib.parse.quote(linked[2] + ".md").replace("%2C", ","))
        
        table = """| 引用番号 | 著者名 | 出版年月 | 論文名 | 会議名 | 概要 | URL |
| --- | --- | ---- | --- | --- | --- | --- |
"""
        for ref in summary.references:
            table += "| {} | {} | {} | {} | {} | {} | {} |\n".format(
                ref.citation_number,
                ref.authors,
                ref.publication_date,
                ref.title.replace("|", "\\|"),
                ref.journal_or_conference.replace("|", "\\|"),
                ref.summary.replace("|", "\\|"),
                "[link]({})".format(ref.url) if ref.url != "" else "",
            )

        time_stats['link'] = time.time() - time_start
        time_start = time.time()
        contents = f"""#LLMSummarized #{model_name.replace(".", "_")} #InstructionV1
# {paper_title}
## まとめ

## まとめ by LLM
{summary.summary}

```bibtex
{bib_formatted}```

![[{target_pdf}]]

## 参考文献
{table}

## 処理時間統計
- 前処理時間: {time_stats.get('preparation', 0):.2f} 秒
- OCR時間: {time_stats.get('ocr', 0):.2f} 秒
- LLM応答時間: {time_stats.get('llm', 0):.2f} 秒
- 論文リンク時間: {time_stats.get('link', 0):.2f} 秒

## トークン数統計
- プロンプトトークン数: {token_stats.get('prompt_tokens', 0):,}
- 出力トークン数: {token_stats.get('completion_tokens', 0):,}
- 合計トークン数: {token_stats.get('total_tokens', 0):,}

"""
        with open(target_md, "w") as f:
            f.write(contents)
        
        if status_display:
            status_display.update_status(target_md, ProcessStatus.COMPLETED)
            
    except Exception as e:
        error_msg = str(e)
        if status_display:
            status_display.update_status(target_md, ProcessStatus.ERROR, error_msg)

from asyncio import Semaphore, gather, sleep
from collections.abc import Awaitable

async def parallel_with_status(tasks: list[Awaitable], concurrency: int, status_display: ProcessStatusDisplay) -> list:
    """複数の非同期タスクを並列実行数の上限を設けつつ並列実行する"""
    assert concurrency > 0

    sem = Semaphore(concurrency)

    async def exec(task):
        async with sem:
            try:
                return await task
            except Exception as e:
                print(f"Task execution error: {e}")

    # TUIを表示しながら並列実行
    with Live(status_display.generate_table(), refresh_per_second=2) as live:
        # 0.5秒ごとにテーブルを更新
        async def update_display():
            while not all(task.done() for task in task_objects):
                live.update(status_display.generate_table())
                await asyncio.sleep(0.5)
            # 最終更新
            live.update(status_display.generate_table())
        
        # タスクオブジェクトを保存して進行状況を監視
        task_objects = [asyncio.create_task(exec(task)) for task in tasks]
        
        # 表示更新タスクを開始
        display_task = asyncio.create_task(update_display())
        
        # すべてのタスクを実行
        results = await gather(*task_objects)
        
        # 表示更新タスクを終了
        display_task.cancel()
        try:
            await display_task
        except asyncio.CancelledError:
            pass
        
        return results

async def process():
    model_name = os.getenv("LLM_MODEL")
    if model_name is None or model_name == "":
        print("環境変数 'LLM_MODEL' が設定されていません。")
        return

    files = glob.glob("*.md")
    paper_linker = linker.PaperLinker(files)
    target_files = []
    for (idx, file) in enumerate(files):
        print("\rMarkdown ファイルをチェックしています {}/{}".format(idx+1, len(files)), end="")
        with open(file) as f:
            contents = f.read()
            head_tags = contents.split("\n")[0]
            # markdown に ignore_tags のタグが含まれていたら無視する
            if any(x in head_tags for x in ignore_tags):
                continue
            target_files.append(file)

    status_display = ProcessStatusDisplay(model_name, target_files)
    
    print(f"\n{len(target_files)}個のMarkdownファイルの処理を開始します...")
    print("Ctrl+Cで中断できます。\n")
    
    tasks = [process_md(model_name, f, paper_linker, status_display) for f in target_files]
    
    try:
        await parallel_with_status(tasks, concurrency=5, status_display=status_display)
        print(f"\n✅ 処理完了: {status_display.completed_count}/{status_display.total_count}ファイル")
    except KeyboardInterrupt:
        print(f"\n⚠️ 処理が中断されました: {status_display.completed_count}/{status_display.total_count}ファイル完了")
    except Exception as e:
        print(f"\n❌ エラーが発生しました: {e}")

if __name__ == "__main__":
    asyncio.run(process())
