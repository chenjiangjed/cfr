from setuptools import setup, find_packages

setup(
    name="cfr",
    version="1.0.0",
    description="CPU Flight Recorder - 7x24 continuous CPU profiling with perf",
    author="CFR Team",
    packages=find_packages(),
    python_requires=">=3.8",
    install_requires=[
        "click>=8.0",
        "rich>=12.0",
    ],
    entry_points={
        "console_scripts": [
            "cfr=cfr.cli:cli",
        ],
    },
    include_package_data=True,
)
