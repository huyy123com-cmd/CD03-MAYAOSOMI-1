
"""Mô phỏng thực thi sản xuất cho xưởng may áo sơ mi.

Mô phỏng chỉ đọc dữ liệu từ SQLite.
Không gọi start_operation() hoặc finish_operation().
Không ghi nhật ký, không trừ vật tư, không thay đổi trạng thái lệnh.
"""

import random
from datetime import timedelta

from db.database import fetch_one, query_df
from services import execution as X
from services import planning as P
from services.common import to_dt, to_str


DEFECT_PROB = {
    "T1": 0.01,
    "T2": 0.03,
    "T3": 0.02,
    "T4": 0.02,
    "T5": 0.01,
}


def station_free_at(ma_tram):
    """Đọc thời điểm trạm hoàn thành gần nhất trong dữ liệu thực tế."""
    row = fetch_one(
        """
        SELECT MAX(thoi_diem_ket_thuc) AS thoi_diem
        FROM nhat_ky_cong_doan
        WHERE ma_tram = ?
        """,
        (ma_tram,),
    )

    return (
        to_dt(row["thoi_diem"])
        if row and row["thoi_diem"]
        else None
    )


def simulate_order(ma_lsx, start_ts, seed=None, station_schedule=None):
    """Mô phỏng một lệnh mà không thay đổi dữ liệu thực tế."""

    rnd = random.Random(seed)

    lsx = fetch_one(
        "SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )

    if lsx is None:
        raise ValueError(f"Không tìm thấy lệnh {ma_lsx}")

    if lsx["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
        raise ValueError(
            f"Lệnh {ma_lsx} không ở trạng thái sản xuất"
        )

    route = P.get_routing(lsx["ma_san_pham"])

    if route.empty:
        raise ValueError(
            f"Sản phẩm {lsx['ma_san_pham']} chưa có quy trình sản xuất"
        )

    # Đọc các công đoạn đã hoàn thành thực tế.
    completed = query_df(
        """
        SELECT DISTINCT ma_tram
        FROM nhat_ky_cong_doan
        WHERE ma_lsx = ?
          AND thoi_diem_ket_thuc IS NOT NULL
        """,
        (ma_lsx,),
    )

    completed_stations = (
        set(completed["ma_tram"].tolist())
        if not completed.empty
        else set()
    )

    # Chỉ mô phỏng các công đoạn chưa hoàn thành.
    pending_route = route[
        ~route["ma_tram"].isin(completed_stations)
    ]

    if pending_route.empty:
        return []

    current_time = to_dt(start_ts)
    events = []

    # Lấy số lượng đầu vào từ dữ liệu thực tế tại công đoạn đầu tiên.
    first_station = pending_route.iloc[0]["ma_tram"]
    quantity = X.input_quantity(ma_lsx, first_station)

    if quantity <= 0:
        raise ValueError(
            f"Số lượng đầu vào tại trạm {first_station} bằng 0"
        )

    if station_schedule is None:
        station_schedule = {}

    for _, station in pending_route.iterrows():

        ma_tram = station["ma_tram"]

        # Thời gian trạm đang bận theo dữ liệu thực tế.
        actual_free = station_free_at(ma_tram)

        # Thời gian trạm đã được xếp trong lần mô phỏng này.
        simulated_free = station_schedule.get(ma_tram)

        available_times = [
            t for t in (actual_free, simulated_free)
            if t is not None
        ]

        start_time = max(
            [current_time] + available_times
        )

        if quantity <= 0:
            break

        standard_time = float(
            station["thoi_gian_chuan_phut"]
        )

        setup_value = station["thoi_gian_chuan_bi_phut"]

        setup_time = (
            float(setup_value)
            if setup_value is not None
            else 0
        )

        actual_duration = (
            setup_time
            + quantity * standard_time * rnd.uniform(1.0, 1.12)
        )

        defect_probability = DEFECT_PROB.get(ma_tram, 0.01)

        defect_quantity = sum(
            rnd.random() < defect_probability
            for _ in range(int(quantity))
        )

        good_quantity = int(quantity) - defect_quantity

        end_time = (
            start_time + timedelta(minutes=actual_duration)
        ).replace(microsecond=0)

        # Chỉ cập nhật lịch mô phỏng trong RAM, không ghi SQLite.
        station_schedule[ma_tram] = end_time

        events.append({
            "ma_lsx": ma_lsx,
            "ma_tram": ma_tram,
            "so_luong_vao": int(quantity),
            "so_luong_dat": good_quantity,
            "so_luong_loi": defect_quantity,
            "bat_dau": to_str(start_time),
            "ket_thuc": to_str(end_time),
            "thoi_gian_phut": round(actual_duration, 2),
        })

        # Sản lượng đạt của công đoạn trước là đầu vào công đoạn sau.
        quantity = good_quantity
        current_time = end_time

    return events


def simulate_released(start_ts, seed=None):
    """Mô phỏng tất cả lệnh đã phát, không thay đổi dữ liệu thực tế."""

    orders = query_df(
        """
        SELECT ma_lsx
        FROM lenh_san_xuat
        WHERE trang_thai = ?
        ORDER BY uu_tien, ma_lsx
        """,
        (P.DA_PHAT_LENH,),
    )

    results = {}

    # Lịch trạm chỉ tồn tại trong bộ nhớ khi chạy mô phỏng.
    station_schedule = {}

    for index, ma_lsx in enumerate(orders["ma_lsx"]):

        order_seed = (
            None if seed is None
            else int(seed) + index
        )

        results[ma_lsx] = simulate_order(
            ma_lsx,
            start_ts,
            seed=order_seed,
            station_schedule=station_schedule,
        )

    return results
