from setuptools import setup, find_packages

setup(
    name="mempool-analyzer",
    version="1.0.0",
    description="Ethereum mempool analyzer — whale tracker, gas spike detector, MEV sandwich finder",
    long_description=open("README.md").read(),
    long_description_content_type="text/markdown",
    author="technicalanalysis00005-cell",
    license="MIT",
    packages=find_packages(),
    python_requires=">=3.8",
    entry_points={
        "console_scripts": [
            "mempool-analyzer=mempool_analyzer.cli:main",
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Topic :: Office/Business :: Financial",
        "Environment :: Console",
    ],
)
