"""Shared visual settings for engineering figures."""
from matplotlib import rc_context

CRITICAL = "#a74928"
CONTROL = "#17687b"
REINFORCEMENT = "#16704a"
REFERENCE = "#526773"
GRID = "#e1e8eb"
TEXT = "#183545"
ACCENT = "#b8860b"

STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.labelsize": 10,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
    "text.color": TEXT,
    "axes.labelcolor": TEXT,
    "xtick.color": TEXT,
    "ytick.color": TEXT,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.facecolor": "white",
}


def figure_style():
    return rc_context(STYLE)
