import pandas as pd
from datetime import datetime
from typing import Any, Optional

def parse_date(date_str: Any) -> Optional[datetime]:
    if pd.isna(date_str) or not date_str:
        return None
    try:
        return pd.to_datetime(date_str)
    except:
        return None
