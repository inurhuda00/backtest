import pandas as pd
import backtrader as bt
import numpy as np
from datetime import time

# === Load data - MINIMAL 1 BULAN untuk 5m ===
df = pd.read_csv("xau_2024_twelvedata.csv", parse_dates=["datetime"])
df.set_index("datetime", inplace=True)

# GUNAKAN 1 BULAN penuh untuk data 5 menit
df = df.loc["2024-01-01":"2024-01-31"].copy()

if "volume" not in df.columns:
    df["volume"] = 0

class MinuteData(bt.feeds.PandasData):
    params = (
        ("datetime", None),
        ("open", "open"),
        ("high", "high"),
        ("low", "low"),
        ("close", "close"),
        ("volume", "volume"),
        ("openinterest", None),
    )

data = MinuteData(dataname=df)

class ICTTurtleSoupStrategy(bt.Strategy):
    params = dict(
        # DISESUAIKAN untuk timeframe 5 menit
        structure_lookback=12,      # 12 candles = 1 jam
        liquidity_lookback=6,       # 6 candles = 30 menit
        ob_lookback=8,              # 8 candles = 40 menit
        ob_threshold=0.3,           
        fvg_min_size=0.03,          # Lebih kecil untuk 5m
        
        # Risk Management
        risk_percent=1.0,
        rr_ratio=2.0,               # Target 2:1 lebih realistis
        
        # Time Filter - DISESUAIKAN timezone
        use_time_filter=False,      # Set True jika mau pakai
        london_start=8,
        london_end=12,
        ny_start=13,
        ny_end=17,
        
        # Turtle Soup - disesuaikan 5m
        turtle_lookback=12,         # 12 candles = 1 jam
        false_breakout_pips=3,      # Lebih kecil untuk 5m
        
        # DEBUG MODE
        debug_mode=True,            # Print detail untuk debugging
    )
    
    def __init__(self):
        self.swing_highs = []
        self.swing_lows = []
        self.trend = 0
        self.liquidity_highs = []
        self.liquidity_lows = []
        self.bullish_obs = []
        self.bearish_obs = []
        self.bullish_fvgs = []
        self.bearish_fvgs = []
        self.trade_count = 0
        self.win_count = 0
        self.signal_count = 0  # Track berapa kali ada sinyal
        
    def log(self, txt):
        dt = self.data.datetime.datetime(0)
        print(f"{dt}: {txt}")
        
    def notify_order(self, order):
        if order.status == order.Completed:
            if not hasattr(order, 'parent') or order.parent is None:
                if order.isbuy():
                    self.log(f"✅ BUY EXECUTED: Price {order.executed.price:.2f}, Size {order.executed.size}")
                elif order.issell():
                    self.log(f"✅ SELL EXECUTED: Price {order.executed.price:.2f}, Size {order.executed.size}")
                    
    def notify_trade(self, trade):
        if trade.isclosed:
            self.trade_count += 1
            if trade.pnl > 0:
                self.win_count += 1
            win_rate = (self.win_count/self.trade_count*100) if self.trade_count > 0 else 0
            self.log(f"🔔 TRADE CLOSED - P/L: ${trade.pnl:.2f}, Total: {self.trade_count}, WR: {win_rate:.1f}%")
    
    def is_in_session(self, dt):
        if not self.params.use_time_filter:
            return True
        hour = dt.hour
        return (self.params.london_start <= hour < self.params.london_end) or \
               (self.params.ny_start <= hour < self.params.ny_end)
    
    def identify_swing_points(self):
        if len(self.data) < self.params.structure_lookback:
            return
            
        high_idx = -self.params.structure_lookback // 2
        is_swing_high = True
        for i in range(-self.params.structure_lookback, 0):
            if i != high_idx and self.data.high[i] >= self.data.high[high_idx]:
                is_swing_high = False
                break
        
        if is_swing_high:
            self.swing_highs.append({
                'price': self.data.high[high_idx],
                'time': self.data.datetime.datetime(high_idx),
                'index': len(self.data) + high_idx
            })
            self.swing_highs = self.swing_highs[-5:]
        
        low_idx = -self.params.structure_lookback // 2
        is_swing_low = True
        for i in range(-self.params.structure_lookback, 0):
            if i != low_idx and self.data.low[i] <= self.data.low[low_idx]:
                is_swing_low = False
                break
                
        if is_swing_low:
            self.swing_lows.append({
                'price': self.data.low[low_idx],
                'time': self.data.datetime.datetime(low_idx),
                'index': len(self.data) + low_idx
            })
            self.swing_lows = self.swing_lows[-5:]
    
    def update_market_trend(self):
        if len(self.swing_highs) >= 2 and len(self.swing_lows) >= 2:
            if (self.swing_highs[-1]['price'] > self.swing_highs[-2]['price'] and
                self.swing_lows[-1]['price'] > self.swing_lows[-2]['price']):
                self.trend = 1
            elif (self.swing_highs[-1]['price'] < self.swing_highs[-2]['price'] and
                  self.swing_lows[-1]['price'] < self.swing_lows[-2]['price']):
                self.trend = -1
            else:
                self.trend = 0
    
    def identify_liquidity_levels(self):
        if len(self.data) < self.params.liquidity_lookback:
            return
            
        highs = [self.data.high[-i] for i in range(1, self.params.liquidity_lookback + 1)]
        recent_high = max(highs)
        self.liquidity_highs.append(recent_high)
        self.liquidity_highs = self.liquidity_highs[-3:]
        
        lows = [self.data.low[-i] for i in range(1, self.params.liquidity_lookback + 1)]
        recent_low = min(lows)
        self.liquidity_lows.append(recent_low)
        self.liquidity_lows = self.liquidity_lows[-3:]
    
    def identify_order_blocks(self):
        if len(self.data) < self.params.ob_lookback:
            return
            
        for i in range(-self.params.ob_lookback, -2):
            # Bullish OB - lebih lenient
            if (self.data.close[i] < self.data.open[i] and
                self.data.close[i+1] > self.data.close[i]):
                
                self.bullish_obs.append({
                    'high': self.data.high[i],
                    'low': self.data.low[i],
                    'time': self.data.datetime.datetime(i)
                })
                
            # Bearish OB - lebih lenient
            if (self.data.close[i] > self.data.open[i] and
                self.data.close[i+1] < self.data.close[i]):
                
                self.bearish_obs.append({
                    'high': self.data.high[i],
                    'low': self.data.low[i],
                    'time': self.data.datetime.datetime(i)
                })
        
        self.bullish_obs = self.bullish_obs[-5:]
        self.bearish_obs = self.bearish_obs[-5:]
    
    def identify_fair_value_gaps(self):
        if len(self.data) < 3:
            return
            
        # Bullish FVG
        if self.data.low[-1] > self.data.high[-3]:
            gap_size = (self.data.low[-1] - self.data.high[-3]) / self.data.close[-2] * 100
            if gap_size > self.params.fvg_min_size:
                self.bullish_fvgs.append({
                    'top': self.data.low[-1],
                    'bottom': self.data.high[-3],
                    'time': self.data.datetime.datetime(-2)
                })
            
        # Bearish FVG
        if self.data.high[-1] < self.data.low[-3]:
            gap_size = (self.data.low[-3] - self.data.high[-1]) / self.data.close[-2] * 100
            if gap_size > self.params.fvg_min_size:
                self.bearish_fvgs.append({
                    'top': self.data.low[-3],
                    'bottom': self.data.high[-1],
                    'time': self.data.datetime.datetime(-2)
                })
            
        self.bullish_fvgs = self.bullish_fvgs[-3:]
        self.bearish_fvgs = self.bearish_fvgs[-3:]
    
    def check_turtle_soup_setup(self):
        if len(self.data) < self.params.turtle_lookback + 2:
            return None
            
        highs = [self.data.high[-i] for i in range(2, self.params.turtle_lookback + 2)]
        lows = [self.data.low[-i] for i in range(2, self.params.turtle_lookback + 2)]
        
        period_high = max(highs)
        period_low = min(lows)
        
        # Bearish Turtle Soup - LEBIH LENIENT
        if (self.data.high[-2] >= period_high * 0.9995 and  # Hampir atau lebih dari high
            self.data.close[-1] < self.data.high[-2] and
            self.data.close[-1] < self.data.open[-1]):
            return 'bearish'
        
        # Bullish Turtle Soup - LEBIH LENIENT
        if (self.data.low[-2] <= period_low * 1.0005 and  # Hampir atau kurang dari low
            self.data.close[-1] > self.data.low[-2] and
            self.data.close[-1] > self.data.open[-1]):
            return 'bullish'
                    
        return None
    
    def find_entry_confluence(self):
        current_time = self.data.datetime.datetime(0)
        if not self.is_in_session(current_time):
            return None
            
        turtle_setup = self.check_turtle_soup_setup()
        
        if turtle_setup:
            self.signal_count += 1
            if self.params.debug_mode:
                self.log(f"🎯 TURTLE SOUP SIGNAL: {turtle_setup.upper()} | Trend: {self.trend}")
        
        # SIMPLIFIED: Hanya butuh Turtle Soup + trend match (ATAU ranging)
        if turtle_setup == 'bullish':
            # Trend bullish ATAU ranging
            if self.trend >= 0:
                if self.params.debug_mode:
                    self.log(f"   → LONG CONDITIONS MET (Trend OK)")
                return 'long'
            else:
                if self.params.debug_mode:
                    self.log(f"   → LONG REJECTED (Trend bearish: {self.trend})")
                    
        elif turtle_setup == 'bearish':
            # Trend bearish ATAU ranging
            if self.trend <= 0:
                if self.params.debug_mode:
                    self.log(f"   → SHORT CONDITIONS MET (Trend OK)")
                return 'short'
            else:
                if self.params.debug_mode:
                    self.log(f"   → SHORT REJECTED (Trend bullish: {self.trend})")
                    
        return None
    
    def calculate_position_size(self, stop_distance):
        account_value = self.broker.getvalue()
        risk_amount = account_value * (self.params.risk_percent / 100)
        position_size = risk_amount / stop_distance
        return max(0.01, round(position_size, 2))  # Gold biasanya 0.01 lot minimum
    
    def next(self):
        # Skip if not enough data
        min_bars = max(self.params.structure_lookback, 
                       self.params.turtle_lookback, 
                       self.params.ob_lookback)
        
        if len(self.data) < min_bars:
            return
            
        # Don't trade if we have an open position
        if self.position:
            return
            
        # Update market analysis
        self.identify_swing_points()
        self.update_market_trend()
        self.identify_liquidity_levels()
        self.identify_order_blocks()
        self.identify_fair_value_gaps()
        
        # Check for entry signal
        signal = self.find_entry_confluence()
        
        if signal == 'long':
            # Stop di bawah recent low
            lows = [self.data.low[-i] for i in range(1, 6)]
            stop = min(lows) - 0.5  # Buffer 0.5 point
            entry = self.data.close[0]
            stop_distance = entry - stop
            
            # Skip if stop too close
            if stop_distance < 0.5:  # Minimum 5 pips untuk Gold
                if self.params.debug_mode:
                    self.log(f"   ❌ LONG SKIPPED: Stop too close ({stop_distance:.2f})")
                return
                
            target = entry + (stop_distance * self.params.rr_ratio)
            size = self.calculate_position_size(stop_distance)
            
            self.buy_bracket(
                size=size,
                price=entry,
                stopprice=stop,
                limitprice=target
            )
            
            self.log(f"📈 LONG ORDER - Entry: {entry:.2f}, Stop: {stop:.2f}, Target: {target:.2f}, Risk: ${stop_distance*size:.2f}")
            
        elif signal == 'short':
            # Stop di atas recent high
            highs = [self.data.high[-i] for i in range(1, 6)]
            stop = max(highs) + 0.5  # Buffer 0.5 point
            entry = self.data.close[0]
            stop_distance = stop - entry
            
            # Skip if stop too close
            if stop_distance < 0.5:  # Minimum 5 pips untuk Gold
                if self.params.debug_mode:
                    self.log(f"   ❌ SHORT SKIPPED: Stop too close ({stop_distance:.2f})")
                return
                
            target = entry - (stop_distance * self.params.rr_ratio)
            size = self.calculate_position_size(stop_distance)
            
            self.sell_bracket(
                size=size,
                price=entry,
                stopprice=stop,
                limitprice=target
            )
            
            self.log(f"📉 SHORT ORDER - Entry: {entry:.2f}, Stop: {stop:.2f}, Target: {target:.2f}, Risk: ${stop_distance*size:.2f}")

if __name__ == "__main__":
    cerebro = bt.Cerebro()
    cerebro.adddata(data)
    cerebro.addstrategy(ICTTurtleSoupStrategy)
    cerebro.broker.setcash(100000.0)
    
    # Commission untuk Gold (biasanya $0.5 per 0.01 lot atau 0.05%)
    cerebro.broker.setcommission(commission=0.0005)
    
    # Add analyzers
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name='tradeanalyzer')
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name='sharperatio')
    cerebro.addanalyzer(bt.analyzers.DrawDown, _name='drawdown')
    cerebro.addanalyzer(bt.analyzers.Returns, _name='returns')
    
    print("=" * 60)
    print("ICT TURTLE SOUP STRATEGY - 5 MINUTE TIMEFRAME")
    print("=" * 60)
    print(f"Starting Portfolio Value: ${cerebro.broker.getvalue():,.2f}")
    print("-" * 60)
    
    the_run = cerebro.run()
    
    print("-" * 60)
    print(f"Final Portfolio Value: ${cerebro.broker.getvalue():,.2f}")
    print("=" * 60)
    
    strat = the_run[0]
    
    # Trade analysis
    trade_analysis = strat.analyzers.tradeanalyzer.get_analysis()
    total_trades = trade_analysis.get('total', {}).get('total', 0)
    
    print(f"\n📊 SIGNAL STATISTICS")
    print(f"Total Turtle Soup Signals Detected: {strat.signal_count}")
    print(f"Total Trades Executed: {total_trades}")
    print(f"Signal-to-Trade Ratio: {(total_trades/strat.signal_count*100):.1f}%" if strat.signal_count > 0 else "N/A")
    
    if total_trades > 0:
        won_trades = trade_analysis.get('won', {}).get('total', 0)
        lost_trades = trade_analysis.get('lost', {}).get('total', 0)
        win_rate = (won_trades / total_trades) * 100
        
        avg_win = trade_analysis.get('won', {}).get('pnl', {}).get('average', 0)
        avg_loss = abs(trade_analysis.get('lost', {}).get('pnl', {}).get('average', 0))
        
        total_won = trade_analysis.get('won', {}).get('pnl', {}).get('total', 0)
        total_lost = abs(trade_analysis.get('lost', {}).get('pnl', {}).get('total', 0))
        profit_factor = total_won / total_lost if total_lost > 0 else float('inf')
        
        net_profit = trade_analysis.get('pnl', {}).get('net', {}).get('total', 0)
        
        print(f"\n💰 TRADE PERFORMANCE")
        print(f"Winning Trades: {won_trades}")
        print(f"Losing Trades: {lost_trades}")
        print(f"Win Rate: {win_rate:.1f}%")
        print(f"Average Win: ${avg_win:.2f}")
        print(f"Average Loss: ${avg_loss:.2f}")
        print(f"Win/Loss Ratio: {avg_win/avg_loss:.2f}" if avg_loss > 0 else "Win/Loss Ratio: ∞")
        print(f"Net Profit: ${net_profit:,.2f}")
        print(f"Profit Factor: {profit_factor:.2f}" if profit_factor != float('inf') else "Profit Factor: ∞")
    else:
        print("\n⚠️  NO TRADES EXECUTED")
        print("Kemungkinan:")
        print("• Data terlalu sedikit (gunakan minimal 1 bulan)")
        print("• Kondisi entry terlalu ketat")
        print("• Pattern Turtle Soup tidak ditemukan dalam periode ini")
    
    # Risk metrics
    drawdown_analysis = strat.analyzers.drawdown.get_analysis()
    max_drawdown = drawdown_analysis.get('max', {}).get('drawdown', 0)
    
    returns_analysis = strat.analyzers.returns.get_analysis()
    total_return = returns_analysis.get('rtot', 0) * 100
    
    sharpe_analysis = strat.analyzers.sharperatio.get_analysis()
    sharpe_ratio = sharpe_analysis.get('sharperatio', None)
    
    print(f"\n⚠️  RISK METRICS")
    print(f"Max Drawdown: {max_drawdown:.2f}%")
    print(f"Total Return: {total_return:.2f}%")
    print(f"Sharpe Ratio: {sharpe_ratio:.2f}" if sharpe_ratio else "Sharpe Ratio: N/A")
    print("=" * 60)
    
    # Plot results
    # cerebro.plot(style="candle", volume=False)  # Uncomment untuk plot