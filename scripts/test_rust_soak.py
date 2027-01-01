"""Run Rust short or formal checks from the standard isolated candidate runner."""

from rust_soak import parse
from rust_soak_container import launch


if __name__ == "__main__":
    launch(*parse())
