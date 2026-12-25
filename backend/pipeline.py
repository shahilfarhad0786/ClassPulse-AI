"""Overlap sequential decode with inference without seeking or dropping frames."""
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from contextlib import contextmanager

@contextmanager
def batches(source, size):
    def read():
        return list(islice(source,size))
    def iterate(pool):
        ready=pool.submit(read)
        while batch:=ready.result():
            ready=pool.submit(read)
            yield batch
    try:
        with ThreadPoolExecutor(max_workers=1,thread_name_prefix='decode') as pool:
            yield iterate(pool)
    finally:
        source.close()
