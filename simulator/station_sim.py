
"""Mô phỏng thực thi sản xuất cho xưởng may áo sơ mi (M3).

Mô phỏng lệnh đã phát qua các trạm theo quy trình sản phẩm.
Không phụ thuộc vào module chất lượng M5 hoặc thiết bị M6.
"""

import random
from datetime import timedelta

from db.database import fetch_one, query_df
from services import execution as X
from services import planning as P
from services.common import to_dt, to_str


# Xác suất phát sinh lỗi giả định theo từng trạm.
DEFECT_PROB = {
    "T1": 0.01,
    "T2": 0.03,
    "T3": 0.02,
    "T4": 0.02,
    "T5": 0.01,
}


def station_free_at(ma_tram):
    """Thời điểm trạm hoàn thành công đoạn gần nhất."""
    row = fetch_one(
        """
        SELECT MAX(thoi_diem_ket_thuc) AS thoi_diem
        FROM nhat_ky_cong_doan
        WHERE ma_tram = ?
        """,
        (ma_tram,),
    )
    return to_dt(row["thoi_diem"]) if row and row["thoi_diem"] else None


def simulate_order(ma_lsx, start_ts, seed=None):
    """Mô phỏng một lệnh qua các công đoạn còn lại."""
    rnd = random.Random(seed)

    lsx = fetch_one(
        "SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )

    if lsx is None:
        raise ValueError(f"Không tìm thấy lệnh {ma_lsx}")

    if lsx["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
        raise ValueError(
            f"Lệnh {ma_lsx} chưa được phát hoặc không ở trạng thái sản xuất"
        )

    route = P.get_routing(lsx["ma_san_pham"])

    if route.empty:
        raise ValueError(
            f"Sản phẩm {lsx['ma_san_pham']} chưa có quy trình sản xuất"
        )

    route = route.set_index("ma_tram")
    current_time = to_dt(start_ts)
    events = []

    while True:
        ma_tram = X.next_station(ma_lsx)

        if ma_tram is None:
            break

        if ma_tram not in route.index:
            raise ValueError(
                f"Không tìm thấy thông tin quy trình của trạm {ma_tram}"
            )

        free_time = station_free_at(ma_tram)

        start_time = (
            max(current_time, free_time)
            if free_time is not None
            else current_time
        )

        quantity = X.input_quantity(ma_lsx, ma_tram)

        if quantity <= 0:
            raise ValueError(
                f"Số lượng đầu vào tại trạm {ma_tram} bằng 0"
            )

        # Bắt đầu công đoạn và ghi nhật ký.
        log_id = X.start_operation(
            ma_lsx,
            ma_tram,
            ts=to_str(start_time),
        )

        standard_time = float(
            route.loc[ma_tram, "thoi_gian_chuan_phut"]
        )
        setup_time = float(
            route.loc[ma_tram, "thoi_gian_chuan_bi_phut"] or 0
        )

        actual_duration = (
            setup_time
            + quantity * standard_time * rnd.uniform(1.0, 1.12)
        )

        # Sinh số lượng lỗi giả định.
        defect_probability = DEFECT_PROB.get(ma_tram, 0.01)
        defect_quantity = sum(
            rnd.random() < defect_probability
            for _ in range(quantity)
        )

        good_quantity = quantity - defect_quantity

        end_time = (
            start_time + timedelta(minutes=actual_duration)
        ).replace(microsecond=0)

        # Kết thúc công đoạn.
        X.finish_operation(
            log_id,
            good_quantity,
            defect_quantity,
            ts=to_str(end_time),
        )

        events.append({
            "ma_lsx": ma_lsx,
            "ma_tram": ma_tram,
            "so_luong_vao": quantity,
            "so_luong_dat": good_quantity,
            "so_luong_loi": defect_quantity,
            "bat_dau": to_str(start_time),
            "ket_thuc": to_str(end_time),
            "thoi_gian_phut": round(actual_duration, 2),
        })

        current_time = end_time

    return events


def simulate_released(start_ts, seed=None):
    """Mô phỏng tất cả lệnh đang ở trạng thái Đã phát lệnh."""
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

    for index, ma_lsx in enumerate(orders["ma_lsx"]):
        order_seed = None if seed is None else int(seed) + index

        results[ma_lsx] = simulate_order(
            ma_lsx,
            start_ts,
            seed=order_seed,
        )

    return results
