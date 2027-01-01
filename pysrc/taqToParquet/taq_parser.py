"""
Parsing of the NYSE TAQ PSV files into PyArrow tables, used by the Parquet
converter (main.py).
"""
import argparse
import logging
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Callable

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
from toolz import pipe

import table_converters as conv
from schemas import MASTER_SCHEMA, MASTERRENAME, TRADERENAME, QUOTERENAME

PARSE_OPTIONS = csv.ParseOptions(delimiter='|')


def identity(x):
    return x


def get_convert_options(schema: pa.Schema, include_missing_columns: bool = False) -> pa.csv.ConvertOptions:
    """Creates CSV convert options for a given schema.

    Sets up column types, boolean true/false values, and date parsers
    based on the input schema.

    Args:
        schema: The PyArrow schema to use for column type conversion.
        include_missing_columns: Add the columns that the file lacks as nulls instead of failing.

    Returns:
        A PyArrow `csv.ConvertOptions` object.
    """
    return csv.ConvertOptions(
        column_types=schema,
        include_columns=schema.names,
        include_missing_columns=include_missing_columns,

        true_values=['Y', '1'],
        false_values=['N', '0'],

        timestamp_parsers=["%Y%m%d"]
    )

def parse_and_convert(file_path: Path, schema: pa.Schema, convs: list,
                      include_missing_columns: bool = False) -> pa.Table:
    """Parses a PSV file into a Pyarrow table and applies a list of transformation function on the table.

    Args:
        file_path: Path to the input PSV file.
        schema: The PyArrow schema for reading the file.
        convs: A list of transformation functions to pipe the table through.
        include_missing_columns: Add the columns that the file lacks as nulls instead of failing.

    Returns:
        The parsed and transformed table.
    """
    convert_options = get_convert_options(schema, include_missing_columns)
    logging.info("  Parsing file %s", file_path)

    table = csv.read_csv(
        file_path,
        parse_options=PARSE_OPTIONS,
        convert_options=convert_options,
        # encoding should be ascii or utf-8 but Security_Description
        # may contain invalid characters
        read_options=csv.ReadOptions(encoding='latin1')
    )
    logging.info("  Renaming and converting")
    return pipe(table, *convs)

def get_first_letter_filter(letters: str) -> Callable[[pa.Table], pa.Table]:
    """The filter of a letter range like "A-K".

    Raises:
        ValueError: If the letter range is malformed.
    """
    if letters == "A-Z":
        return identity
    start_char, end_char = letters.split('-')
    if len(start_char) != 1 or len(end_char) != 1:
        raise ValueError("Range must consist of single characters.")
    return partial(conv.letter_filter, start_char, end_char)

def parse_master(src: Path, datestr: str, first_letter_filter: Callable,
                 includetestsymbols: bool) -> tuple[pa.Table, Callable]:
    """Parses the master table.

    Returns:
        The master table, and the test symbol filter to apply on the trade and quote tables.
    """
    # Older files lack the newest exchange flags
    master = parse_and_convert(src / f"EQY_US_ALL_REF_MASTER_{datestr}.psv", MASTER_SCHEMA, [first_letter_filter],
                               include_missing_columns=True)
    # like the taq module, a missing flag means that the symbol is not traded there
    idx = master.schema.get_field_index('TradedOn24X')
    master = master.set_column(idx, 'TradedOn24X', pc.fill_null(master['TradedOn24X'], False))
    if includetestsymbols:
        master_extra_conv = extra_conv = identity
    else:
        test_symbols = master['Symbol'].filter(master['Test_Symbol_Flag'])
        master_extra_conv = lambda t: t.filter(pc.invert(t['Test_Symbol_Flag']))
        extra_conv = partial(conv.test_symbol_filter, test_symbols)

    master = pipe(master, master_extra_conv, conv.symbol_conv,
                  partial(conv.convert_date_strings_to_date32, ['Effective_Date']),
                  partial(conv.rename, MASTERRENAME))
    return master, extra_conv

def get_quote_files(src: Path, datestr: str, letters: str) -> list[Path]:
    """The quote files of a letter range. There is one file per first letter."""
    return list(src.glob(f"SPLITS_US_ALL_BBO_[{letters}]_{datestr}.psv"))

def get_quote_convs(extra_conv: Callable) -> list[Callable]:
    """The transformations of a quote file. The first letter filter happens in get_quote_files."""
    return [extra_conv, conv.symbol_conv,
            partial(conv.trim_dict_encode, ['FINRA_BBO_Indicator']),
            partial(conv.convert_time_strings_to_duration_ns, ['Time', 'Participant_Timestamp', 'FINRA_ADF_Timestamp']),
            partial(conv.rename, QUOTERENAME)]

def get_trade_convs(first_letter_filter: Callable, extra_conv: Callable) -> list[Callable]:
    """The transformations of the trade file, which holds all symbols."""
    return [first_letter_filter, extra_conv, conv.symbol_conv,
            partial(conv.trim_dict_encode, ['Sale Condition']),
            partial(conv.convert_time_strings_to_duration_ns, ['Time', 'Participant Timestamp', 'Trade Reporting Facility TRF Timestamp']),
            partial(conv.rename, TRADERENAME)]

def parse_yyyymmdd(date_str: str):
    """
    Converts a YYYYMMDD string to a datetime.datetime object.

    Args:
        date_str: The date string in 'YYYYMMDD' format (e.g., '20250701').

    Returns:
        A datetime.datetime object.
    """
    try:
        return datetime.strptime(date_str, '%Y%m%d')
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"Invalid date format: '{date_str}'. Expected YYYYMMDD (e.g., 20250701)."
        )
