from importlib.resources import files
from rapidfuzz.process import extractOne
import glob
import pandas as pd
import urllib.parse
import re
from enum import Enum
import sys
import time

class LinkProbability(Enum):
    Matched = 1
    Maybe = 2
    Unmatched = 3

class PaperLinker:
    files = []
    papers = pd.Series([])

    def __init__(self, files):
        papers = []
        for file in files:
            md_name = file.replace(".md", "")
            self.files.append(md_name)
            papers.append(md_name.lower())
        self.papers = pd.Series(papers)
    
    def extractOne(self, paper):
        q = paper.lower().replace(":", "_").replace("/", "")
        res = extractOne(q, self.papers)
        if res[1] >= 95:
            return (LinkProbability.Matched, res[1], self.files[res[2]])
        elif res[1] >= 80:
            return (LinkProbability.Maybe, res[1], self.files[res[2]])
        else:
            return (LinkProbability.Unmatched, res[1], None)
        
    def link(self, table_md):
        table = convert_markdown_table_to_dict(table_md)
        for row in table:
            if row.get("論文名", None) is None:
                print(row)
            paper = row["論文名"]
            matches = re.findall(r'\[\[(.*?)\]\]|\[(.*?)\]\((.*?)\)', paper)
            if len(matches) == 1:
                if matches[0][0]:
                    paper = matches[0][0]
                elif matches[0][1]:
                    paper = matches[0][1]

            res = self.extractOne(paper)
            if res[0] == LinkProbability.Unmatched:
                continue
            elif res[0] == LinkProbability.Maybe:
                #print(f"Maybe: {paper} => {res[2]} ({res[1]})")
                continue
            elif res[0] == LinkProbability.Matched:
                row["論文名"] = "[{}]({})".format(paper, urllib.parse.quote(res[2] + ".md").replace("%2C", ","))
                #print(f"Matched: {paper} => {res[2]} ({res[1]})")
            else:
                print("Error")
        return convert_dict_to_markdown_table(table)

    def relink_file(self, file):
        print(f"Relinking: {file}")
        with open(file) as f:
            content = f.read()
            if len(content) == 0:
                raise Exception(f"Error: {file} is empty")
        lines = content.split("\n")
        if len(lines) < 1:
            raise Exception(f"Error: {file} is too short")
        if "#NotFound" in lines[0] or "#Ignore" in lines[0] or "#NeedToBuy" in lines[0]:
            # No paper found or unrelated file
            return

        bodies = content.split("\n## 参考文献\n")
        if len(bodies) != 2:
            raise Exception(f"Error: {file} does not contain '## 参考文献'")
        linked_table = self.link(bodies[1])
        contents = bodies[0] + "\n## 参考文献\n" + linked_table
        with open(file, "w") as f:
            f.write(contents)
        print(f"Relinked: {file}")

def convert_markdown_table_to_dict(markdown_table):
    # Split the markdown table into lines
    lines = markdown_table.strip().split("\n")
    
    # Extract headers
    headers = [header.strip() for header in lines[0].strip('|').split('|')]
    
    # Extract rows
    rows = []
    for line in lines[2:]:  # Skip the header and separator lines
        if line.strip():  # Avoid empty lines
            values = [value.strip() for value in line.strip('|').split('|')]
            row_dict = dict(zip(headers, values))
            rows.append(row_dict)
    
    return rows

def convert_dict_to_markdown_table(dict_list):
    if not dict_list:
        return ""
    
    # Extract headers from the first dictionary
    headers = dict_list[0].keys()
    
    # Create the header row
    header_row = "| " + " | ".join(headers) + " |"
    
    # Create the separator row
    separator_row = "| " + " | ".join(["---"] * len(headers)) + " |"
    
    # Create the data rows
    data_rows = []
    for item in dict_list:
        row = "| " + " | ".join(item.get(header, "") for header in headers) + " |"
        data_rows.append(row)
    
    # Combine all parts into a single markdown table string
    markdown_table = "\n".join([header_row, separator_row] + data_rows)
    
    return markdown_table

if __name__ == "__main__":
    files = glob.glob("*.md")
    loop = False
    if len(sys.argv) > 1:
        target_files = [sys.argv[1]]
        if len(sys.argv) > 2:
            loop = sys.argv[2] == "loop"
    else:
        target_files = files
    while True:
        linker = PaperLinker(files)
        error_files = []
        for file in target_files:
            try:
                linker.relink_file(file)
            except Exception as e:
                print(f"Error relinking {file}: {e}")
                error_files.append(file)
        for ef in error_files:
            print(f"- {ef}")
        if not loop:
            break
        files = glob.glob("*.md")
        time.sleep(5)
