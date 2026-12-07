"""
runs the main experiment (connecting to VPNs and collecting the web
objects for the provided countries/domains). Runs via OpenVPN on Linux; browsers
are undetected-Chromium and need a display, so on a headless box run this under
xvfb-run

Command line arguments:
    -w/--websites <csv> (required): countries + top domains, one country per row
                                     ("Country,domain1,domain2,..." or "Country secrank,...")
    -o/--output   <csv> (required): output CSV of scraped web objects
    -l/--log_file <file>(required): log file
    --resume:                       append to -o and skip countries already recorded
                                     in <output>.done instead of overwriting
    --no-vpn:                       crawl from the host's own connection
"""
import argparse
import logging
import os

import nodriver as uc

from core import scrape


def _setup_logging(log_file: str) -> None:
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    fh = logging.FileHandler(log_file)
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%H:%M:%S"))

    logger.handlers = [fh, ch]

    for noisy in ("websockets", "websockets.client", "websockets.server",
                  "websockets.protocol", "nodriver", "uc", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-w", "--websites", type=str, required=True, help="The csv file of websites.")
    parser.add_argument("-o", "--output", type=str, required=True, help="The output csv file.")
    parser.add_argument("-l", "--log_file", type=str, required=True)
    parser.add_argument("--resume", action="store_true",
                        help="Append to -o and skip countries already in <output>.done "
                             "instead of overwriting.")
    parser.add_argument("--no-vpn", action="store_true", help="Crawl without connecting to a VPN.")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.log_file)), exist_ok=True)
    _setup_logging(args.log_file)
    logging.info(f"[RUN] websites={args.websites} output={args.output} resume={args.resume}")

    try:
        await scrape.scrape(args.websites, args.output, resume=args.resume, no_vpn=args.no_vpn)
    except Exception as e:
        logging.exception(f"[FATAL] run aborted: {e}")


if __name__ == '__main__':
    uc.loop().run_until_complete(main())
