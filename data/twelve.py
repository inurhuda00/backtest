import requests
import pandas as pd

def fetch_xau_twelve(symbol="XAU/USD", interval="1day",
                     start_date="2024-01-01", end_date="2024-12-31",
                     apikey="YOUR_API_KEY"):
    """
    Mengambil data historis XAU/USD dari Twelve Data antara start_date dan end_date.
    ```
    """

    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": interval,
        "start_date": start_date,
        "end_date": end_date,
        "apikey": apikey,
        # "outputsize": 365  # bisa ditambahkan jika perlu
    }

    resp = requests.get(url, params=params)
    data = resp.json()
    # jika error
    if "status" in data and data["status"] == "error":
        raise Exception(f"Twelve Data error: {data.get('message')}")

    # data["values"] adalah list dict (tiap dict: datetime, open, high, low, close, volume)
    df = pd.DataFrame(data["values"])
    # konversi kolom ke tipe numeric
    for col in ["open", "high", "low", "close", "volume"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    # ubah kolom datetime ke index
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.set_index("datetime")
    # sort ascending berdasarkan waktu
    df = df.sort_index()
    return df

if __name__ == "__main__":
    apikey = "cb06c1c17e224fdca2365bcc0015f0eb"
    symbol = "XAU/USD"
    interval = "5min"

    from datetime import datetime, timedelta

    start = datetime(2024, 1, 1)
    end = datetime(2024, 12, 31)

    current = start
    first = True  # untuk header CSV

    while current <= end:
        # tentukan akhir bulan
        month_end = (current.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if month_end > end:
            month_end = end

        print(f"Fetching {current.date()} → {month_end.date()}")

        df = fetch_xau_twelve(
            symbol=symbol,
            interval=interval,
            start_date=current.strftime("%Y-%m-%d"),
            end_date=month_end.strftime("%Y-%m-%d"),
            apikey=apikey
        )

        if not df.empty:
            df.to_csv("xau_2024_twelvedata.csv", mode="a", header=first)
            first = False  # setelah bulan pertama, jangan tulis header lagi

        current = month_end + timedelta(days=1)

    print("Selesai! Data sudah tersimpan di xau_2024_twelvedata.csv")