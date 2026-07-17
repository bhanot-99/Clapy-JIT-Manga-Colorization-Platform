"""Setuptools shim so `pip install -e .` works alongside pyproject.toml.

This is the standard bridge for projects that want Poetry for dependency
management but pip fallback for environments without poetry.

Dependencies and metadata are still sourced from pyproject.toml.
"""
from setuptools import find_packages, setup

setup()
