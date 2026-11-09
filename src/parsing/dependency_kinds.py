"""Recognize excluded drawing assets and a small set of TeX system libraries.

Drawing input remains a figure leaf with its original source expression. This
never supplies missing prose, arbitrary style files, or filesystem access.
"""
from pathlib import PurePosixPath


def kind(target):
    target=target.strip().strip('"').strip("'")
    path=PurePosixPath(target)
    if path.is_absolute() or '..' in path.parts or '\\' in target:return None
    if target.endswith(('.pgf','.tikz','.pdf_tex')):return 'drawing'
    if target in ('glyphtounicode','glyphtounicode.tex','ts1ptm.fd','xy','xy.tex'):return 'layout'
    return None
