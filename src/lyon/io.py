"""Bounded CSV inspection with identifiers preserved as text."""

import csv
from pathlib import Path

import pandas as pd


def csv_options(path):
    with Path(path).open("rb") as stream:
        sample = stream.read(65536)
    encoding = "utf-8-sig"
    try:
        # A sample may end in the middle of a UTF-8 character.
        text = sample.decode(encoding, errors="strict")
    except UnicodeDecodeError as error:
        if error.reason == "unexpected end of data":
            text = sample[:error.start].decode(encoding)
        else:
            encoding = "cp1252"
            text = sample.decode(encoding)
    lines = text.splitlines()
    sample = "\n".join(lines[:20])
    try:
        separator = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        header = lines[0] if lines else ""
        separator = max(",;\t|", key=header.count)
    return {"encoding": encoding, "sep": separator}


def read_csv(path, **kwargs):
    return pd.read_csv(
        path, **csv_options(path), dtype="string", keep_default_na=False,
        na_values=[""], **kwargs,
    )


def csv_chunks(path, chunksize=50000, **kwargs):
    with read_csv(path, chunksize=chunksize, **kwargs) as reader:
        yield from reader
