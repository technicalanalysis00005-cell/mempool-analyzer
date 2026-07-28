from setuptools import setup, find_packages

setup(
    name="mempool-analyzer",
    version="0.1.0",
    description="Ethereum mempool analyzer — real-time pending tx monitoring, gas tracking, and MEV detection",
    packages=find_packages(),
    python_requires=">=3.10",
    install_requires=[
        "websockets>=12.0",
        "requests>=2.31.0",
        "rich>=13.7.0",
        "click>=8.1.0",
    ],
    entry_points={
        "console_scripts": [
            "mempool=mempool_analyzer.cli:main",
        ],
    },
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Topic :: Software Development :: Libraries",
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
    ],
)
