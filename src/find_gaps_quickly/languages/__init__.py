"""The languages this tool can read. Add a new reader to READERS."""

from find_gaps_quickly.languages.base import LanguageReader
from find_gaps_quickly.languages.python import PythonReader

READERS: tuple[LanguageReader, ...] = (PythonReader(),)

READER_BY_LANGUAGE = {reader.language: reader for reader in READERS}
LANGUAGE_BY_EXTENSION = {
    extension: reader.language for reader in READERS for extension in reader.extensions
}
