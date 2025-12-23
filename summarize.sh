#!/bin/bash

DIR=$(cd $(dirname $0); pwd)
if [ -h $0 ]; then
    SCRIPT=$(readlink $0)
    DIR=$(cd $(dirname $SCRIPT); pwd)
fi

source $DIR/venv/bin/activate
OMP_NUM_THREADS=$(nproc) python3 $DIR/summarize.py
