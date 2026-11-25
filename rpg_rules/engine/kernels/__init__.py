"""Noyaux de résolution disponibles, référencés par `kernel.id` dans chaque paquet de système."""
from .d20 import D20Kernel

KERNELS = {"d20": D20Kernel}
