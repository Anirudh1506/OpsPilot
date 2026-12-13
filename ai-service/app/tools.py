from typing import TypedDict

class TimeRange(TypedDict):
    start_time: str
    end_time: str

def get_metrics(
    service_names: list[str],
    time_range: TimeRange
) -> dict:
    
    pass