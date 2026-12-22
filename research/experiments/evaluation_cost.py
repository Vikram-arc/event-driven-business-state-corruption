"""Offline detector evaluation cost measurement."""

import time


def measure(function, *args, **kwargs):

    wall_started = time.perf_counter_ns()
    cpu_started = time.process_time_ns()

    result = function(*args, **kwargs)

    cpu_elapsed = (
        time.process_time_ns() - cpu_started
    )

    wall_elapsed = (
        time.perf_counter_ns() - wall_started
    )

    return result, {
        "wall_time_ns": wall_elapsed,
        "cpu_time_ns": cpu_elapsed,
        "measurement_scope": (
            "Offline evaluation only"
        )
    }


def evidence_size(loader_summary, source_names):

    sources = loader_summary["sources"]

    available = []
    missing = []

    for name in sorted(set(source_names)):

        record = sources.get(name, {})

        if record.get("status") == "LOADED":

            available.append({
                "source": name,
                "size_bytes": record["size_bytes"]
            })

        else:
            missing.append(name)

    return {
        "available_sources": available,
        "missing_sources": missing,
        "total_available_bytes": sum(
            item["size_bytes"]
            for item in available
        ),
        "complete": not missing,
        "measurement_scope": (
            "Serialized evidence input size"
        )
    }
