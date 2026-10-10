from dataclasses import dataclass, asdict
from typing import Optional


@dataclass(frozen=True)
class MarketQuote:
    provider: str
    asset_class: str
    instrument_type: str
    symbol: str
    market_id: str
    observed_at_utc: str
    bid: Optional[float] = None
    ask: Optional[float] = None
    mark_price: Optional[float] = None
    source_timestamp_utc: Optional[str] = None
    quote_integrity: str = "UNKNOWN"

    def to_dict(self):
        return asdict(self)
