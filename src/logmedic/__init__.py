"""LogMedic: diagnose backend incidents from raw logs."""

from .core import Diagnosis, diagnose

__version__ = "0.1.0"
__all__ = ["Diagnosis", "diagnose", "__version__"]
