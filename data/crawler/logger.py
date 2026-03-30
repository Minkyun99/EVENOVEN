import logging
import os


def build_logger(source: str, part: int, dt: str, data_root: str) -> logging.Logger:
    logger_name = f"crawler.{source}.part{part}.{dt}"
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if logger.handlers:
        return logger

    log_dir = os.path.join(data_root, "logs", source, f"part={part}")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"dt={dt}.log")

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger
