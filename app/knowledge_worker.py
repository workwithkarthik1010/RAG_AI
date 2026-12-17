import sys

from app.main import process_knowledge_source_job


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("A knowledge source ID is required")
    process_knowledge_source_job(int(sys.argv[1]))


if __name__ == "__main__":
    main()
