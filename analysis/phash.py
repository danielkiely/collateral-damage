import argparse
import csv
import logging
import os

import imagehash
from PIL import Image, ImageStat
from tqdm import tqdm

SCREENSHOT_MIN_BYTES = 5 * 1024
BLANK_STDDEV_THRESHOLD = 9.0

DIR_TO_COLUMN = {
    "googlecloud": "gcp",
}

DEFAULT_MAIN_DIR = "scratch"
DEFAULT_OUTPUT = "results/Screenshots/phash_results.csv"
DEFAULT_LOG = "results/Screenshots/phash.log"
MAX_DISTANCE = 64  # bits in a 64-bit pHash; used when a provider failed to capture


def _phash(path: str):
    try:
        if not os.path.exists(path) or os.path.getsize(path) < SCREENSHOT_MIN_BYTES:
            return None
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            if all(mn == mx for mn, mx in rgb.getextrema()):
                return None  # perfectly uniform
            try:
                stddev = ImageStat.Stat(rgb).stddev
            except ValueError:
                return None  # near-uniform; PIL variance underflowed
            if max(stddev) < BLANK_STDDEV_THRESHOLD:
                return None
            return imagehash.phash(img)
    except Exception as e:
        logging.error(f"phash failed for {path}: {e}")
        return None


def _country_dirs(directory: str) -> set[str]:
    if not os.path.isdir(directory):
        return set()
    return {d for d in os.listdir(directory) if os.path.isdir(os.path.join(directory, d))}


def discover_countries(main_dir: str) -> list[str]:
    """Countries present in both baseline runs (intersection)."""
    b1 = _country_dirs(os.path.join(main_dir, "baseline1"))
    b2 = _country_dirs(os.path.join(main_dir, "baseline2"))
    return sorted(b1 & b2)


def discover_providers(main_dir: str, require_complete: bool = True) -> list[str]:
    if not os.path.isdir(main_dir):
        return []
    candidates = sorted(
        e for e in os.listdir(main_dir)
        if e not in ("baseline1", "baseline2")
        and os.path.isdir(os.path.join(main_dir, e))
    )
    if not require_complete:
        return candidates
    complete, incomplete = [], []
    for p in candidates:
        if os.path.exists(os.path.join(main_dir, p, ".complete")):
            complete.append(p)
        else:
            incomplete.append(p)
    if incomplete:
        logging.warning(
            f"skipping in-progress providers (no .complete sentinel): {incomplete}. "
            "Pass --providers to include them explicitly."
        )
    return complete


def compute_distances(main_dir: str, output_file: str, providers: list[str],
                      max_distance: int = MAX_DISTANCE) -> None:
    countries = discover_countries(main_dir)
    if not countries:
        raise SystemExit(f"No countries found in both {main_dir}/baseline1 and {main_dir}/baseline2")
    columns = [DIR_TO_COLUMN.get(p, p) for p in providers]
    logging.info(f"Countries ({len(countries)}): {countries}")
    logging.info(f"Providers: {list(zip(providers, columns))}")

    os.makedirs(os.path.dirname(os.path.abspath(output_file)) or ".", exist_ok=True)

    with open(output_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Country", "Screenshot", "pHashDifference_baseline"] + columns)

        for country in countries:
            b1_dir = os.path.join(main_dir, "baseline1", country)
            b2_dir = os.path.join(main_dir, "baseline2", country)
            common = sorted(set(os.listdir(b1_dir)) & set(os.listdir(b2_dir)))
            logging.info(f"{country}: {len(common)} screenshots common to both baselines")

            for screenshot in tqdm(common, desc=country):
                b1_hash = _phash(os.path.join(b1_dir, screenshot))
                b2_hash = _phash(os.path.join(b2_dir, screenshot))
                if b1_hash is None or b2_hash is None:
                    continue

                row = [country, screenshot, b2_hash - b1_hash]
                for prov in providers:
                    p_path = os.path.join(main_dir, prov, country, screenshot)
                    if os.path.isfile(p_path):
                        p_hash = _phash(p_path)
                        row.append(max_distance if p_hash is None else p_hash - b1_hash)
                    else:
                        row.append(max_distance)
                writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-m", "--main_dir", default=DEFAULT_MAIN_DIR,
                        help=f"Dir containing baseline1/, baseline2/, and per-provider subdirs (default: {DEFAULT_MAIN_DIR}).")
    parser.add_argument("-o", "--output", default=DEFAULT_OUTPUT,
                        help=f"Output CSV path (default: {DEFAULT_OUTPUT}).")
    parser.add_argument("-l", "--log_file", default=DEFAULT_LOG,
                        help=f"Log file path (default: {DEFAULT_LOG}).")
    parser.add_argument("--providers", nargs="+", default=None,
                        help="Override provider list. Default: all non-baseline subdirs of --main_dir.")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.log_file)) or ".", exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[logging.FileHandler(args.log_file), logging.StreamHandler()],
    )

    providers = args.providers or discover_providers(args.main_dir)
    if not providers:
        raise SystemExit(f"No provider subdirs under {args.main_dir} (and --providers not given)")

    compute_distances(args.main_dir, args.output, providers)
    logging.info(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
