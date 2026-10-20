# Sentinel Database Schema

Generated from SQLite schema metadata only.
No trading records are read or modified.

## Index: `idx_alerts_symbol_time`

```sql
CREATE INDEX idx_alerts_symbol_time
            ON alerts(symbol, window_start)
        
```

## Index: `idx_market_price_observations_symbol_time`

```sql
CREATE INDEX idx_market_price_observations_symbol_time
            ON market_price_observations(
                symbol,
                observed_at
            )
        
```

## Index: `idx_market_promotions_state`

```sql
CREATE INDEX idx_market_promotions_state
            ON market_promotions(promotion_state)
        
```

## Index: `idx_market_windows_symbol_time`

```sql
CREATE INDEX idx_market_windows_symbol_time
            ON market_windows(symbol, window_start)
        
```

## Index: `idx_paper_events_symbol_time`

```sql
CREATE INDEX idx_paper_events_symbol_time
            ON paper_events(symbol, window_start)
        
```

## Index: `idx_paper_trades_status`

```sql
CREATE INDEX idx_paper_trades_status
            ON paper_trades(status)
        
```

## Index: `idx_paper_trades_symbol`

```sql
CREATE INDEX idx_paper_trades_symbol
            ON paper_trades(symbol)
        
```

## Index: `idx_position_price_integrity_history_market_time`

```sql
CREATE INDEX idx_position_price_integrity_history_market_time

            ON position_price_integrity_history (
                market_id,
                observed_at
            )
        
```

## Index: `idx_position_price_integrity_history_symbol_time`

```sql
CREATE INDEX idx_position_price_integrity_history_symbol_time

            ON position_price_integrity_history (
                symbol,
                observed_at
            )
        
```

## Index: `idx_signal_episodes_symbol_status`

```sql
CREATE INDEX idx_signal_episodes_symbol_status
            ON signal_episodes(
                symbol,
                status
            )
        
```

## Index: `idx_universe_snapshots_coin_time`

```sql
CREATE INDEX idx_universe_snapshots_coin_time
            ON universe_snapshots(
                coin_id,
                snapshot_time
            )
        
```

## Index: `idx_universe_snapshots_symbol_time`

```sql
CREATE INDEX idx_universe_snapshots_symbol_time
            ON universe_snapshots(
                symbol,
                snapshot_time
            )
        
```

## Table: `alerts`

```sql
CREATE TABLE alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                created_at INTEGER NOT NULL,

                direction TEXT NOT NULL,
                confidence TEXT NOT NULL,
                anomaly_score INTEGER NOT NULL,

                reference_price REAL,

                trade_ratio REAL,
                notional_ratio REAL,
                range_ratio REAL,

                buy_pct REAL,
                price_change_pct REAL,

                status TEXT NOT NULL DEFAULT 'PAPER',

                UNIQUE(symbol, window_start)
            )
```

## Table: `live_watchlist`

```sql
CREATE TABLE live_watchlist (
                market_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                ticker TEXT,
                source TEXT NOT NULL,
                mark_price REAL,
                updated_at INTEGER NOT NULL
            )
```

## Table: `market_price_observations`

```sql
CREATE TABLE market_price_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                observed_at INTEGER NOT NULL,
                price REAL NOT NULL,
                price_source TEXT NOT NULL,

                UNIQUE(
                    symbol,
                    observed_at,
                    price_source
                )
            )
```

## Table: `market_promotions`

```sql
CREATE TABLE market_promotions (
                coin_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                market_id TEXT,
                injective_ticker TEXT,

                promotion_state TEXT NOT NULL,

                qualifying_count INTEGER NOT NULL DEFAULT 0,
                normal_count INTEGER NOT NULL DEFAULT 0,

                candidate_state TEXT,
                candidate_score REAL,

                first_seen INTEGER,
                last_seen INTEGER,
                promoted_at INTEGER,
                demoted_at INTEGER,

                match_method TEXT
            , last_processed_snapshot INTEGER)
```

## Table: `market_windows`

```sql
CREATE TABLE market_windows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                window_end INTEGER NOT NULL,

                open_price REAL,
                close_price REAL,
                high_price REAL,
                low_price REAL,

                price_change_pct REAL,
                price_range_pct REAL,

                trade_count INTEGER NOT NULL,
                quantity REAL NOT NULL,
                notional REAL NOT NULL,

                liquidations INTEGER NOT NULL, buy_trades INTEGER, sell_trades INTEGER, buy_quantity REAL, sell_quantity REAL, buy_pct REAL, long_liquidations INTEGER, short_liquidations INTEGER,

                UNIQUE(market_id, window_start)
            )
```

## Table: `paper_events`

```sql
CREATE TABLE paper_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                detected_at INTEGER NOT NULL,
                window_start INTEGER NOT NULL,

                reference_price REAL NOT NULL,

                anomaly_score INTEGER NOT NULL,

                trade_ratio REAL,
                notional_ratio REAL,
                range_ratio REAL,

                price_5m REAL,
                price_15m REAL,
                price_30m REAL,
                price_60m REAL,

                return_5m REAL,
                return_15m REAL,
                return_30m REAL,
                return_60m REAL, buy_pct REAL, price_change_pct REAL, long_liquidations INTEGER, short_liquidations INTEGER, direction TEXT, direction_score INTEGER, direction_reasons TEXT,

                UNIQUE(symbol, window_start)
            )
```

## Table: `paper_settings`

```sql
CREATE TABLE paper_settings (

                id INTEGER PRIMARY KEY
                    CHECK (id = 1),

                account_balance REAL NOT NULL
                    DEFAULT 100.00,

                risk_per_trade_pct REAL NOT NULL
                    DEFAULT 1.0,

                max_portfolio_risk_pct REAL NOT NULL
                    DEFAULT 5.0,

                max_open_positions INTEGER NOT NULL
                    DEFAULT 5,

                stop_loss_pct REAL NOT NULL
                    DEFAULT 1.0,

                risk_reward_ratio REAL NOT NULL
                    DEFAULT 2.0,

                updated_at INTEGER NOT NULL
            )
```

## Table: `paper_trades`

```sql
CREATE TABLE paper_trades (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                alert_id INTEGER NOT NULL UNIQUE,

                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,

                opened_at INTEGER NOT NULL,
                closed_at INTEGER,

                entry_price REAL NOT NULL,
                stop_price REAL NOT NULL,
                target_price REAL NOT NULL,

                quantity REAL NOT NULL,
                position_notional REAL NOT NULL,

                risk_amount REAL NOT NULL,
                risk_pct REAL NOT NULL,
                risk_reward_ratio REAL NOT NULL,

                status TEXT NOT NULL DEFAULT 'OPEN',

                exit_price REAL,
                exit_reason TEXT,

                pnl_amount REAL,
                pnl_pct REAL, market_id TEXT,

                FOREIGN KEY(alert_id)
                    REFERENCES alerts(id)
            )
```

## Table: `position_market_health`

```sql
CREATE TABLE position_market_health (
                market_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,

                last_mark_price REAL,

                last_attempt_at INTEGER,
                last_success_at INTEGER,
                last_failure_at INTEGER,

                consecutive_failures INTEGER
                    NOT NULL DEFAULT 0,

                total_successes INTEGER
                    NOT NULL DEFAULT 0,

                total_failures INTEGER
                    NOT NULL DEFAULT 0,

                last_error TEXT,

                health_status TEXT
                    NOT NULL DEFAULT 'UNKNOWN',

                health_changed_at INTEGER,

                updated_at INTEGER NOT NULL
            )
```

## Table: `position_price_integrity`

```sql
CREATE TABLE position_price_integrity (
                market_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,

                mark_price REAL,
                best_bid REAL,
                best_ask REAL,
                mid_price REAL,

                spread_pct REAL,
                mark_mid_divergence_pct REAL,

                integrity_status TEXT
                    NOT NULL DEFAULT 'UNKNOWN',

                last_error TEXT,

                observed_at INTEGER,
                updated_at INTEGER NOT NULL
            )
```

## Table: `position_price_integrity_history`

```sql
CREATE TABLE position_price_integrity_history (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                market_id TEXT NOT NULL,
                symbol TEXT NOT NULL,

                mark_price REAL NOT NULL,
                best_bid REAL NOT NULL,
                best_ask REAL NOT NULL,
                mid_price REAL,

                spread_pct REAL,
                mark_mid_divergence_pct REAL,

                integrity_status TEXT NOT NULL,

                observed_at INTEGER NOT NULL
            )
```

## Table: `signal_episodes`

```sql
CREATE TABLE signal_episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,

                started_window INTEGER NOT NULL,
                last_qualified_window INTEGER NOT NULL,
                closed_window INTEGER,

                status TEXT NOT NULL DEFAULT 'OPEN',

                opening_alert_id INTEGER,

                UNIQUE(
                    symbol,
                    started_window,
                    direction
                )
            )
```

## Table: `system_health`

```sql
CREATE TABLE system_health (
                component TEXT PRIMARY KEY,
                last_heartbeat INTEGER NOT NULL,
                status TEXT NOT NULL,
                details TEXT
            )
```

## Table: `universe_snapshots`

```sql
CREATE TABLE universe_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                coin_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                name TEXT,

                snapshot_time INTEGER NOT NULL,

                price REAL,
                market_cap REAL,
                volume_24h REAL,

                move_1h REAL,
                move_24h REAL,
                move_7d REAL,

                market_cap_rank INTEGER,

                UNIQUE(
                    coin_id,
                    snapshot_time
                )
            )
```

