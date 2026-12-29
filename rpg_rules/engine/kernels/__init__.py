"""Noyaux de résolution disponibles, référencés par `kernel.id` dans chaque paquet de système."""
from .d20 import D20Kernel
from .degrees import DegreesKernel

KERNELS = {"d20": D20Kernel, "d20_degrees": DegreesKernel}
