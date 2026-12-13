"""M2 Lệnh sản xuất và điều độ."""

import pandas as pd

from db.database import query_df, transaction
from services.common import (
    due_in_work_minutes,
    now_str,
    to_dt,
    to_str,
    work_minutes_to_dt,
)

# ---------- Vòng đời trạng thái lệnh ----------
MOI_TAO = "Mới tạo"
DA_LAP_LICH = "Đã lập lịch"
DA_PHAT_LENH = "Đã phát lệnh"
DANG_SX = "Đang sản xuất"
TAM_DUNG = "Tạm dừng"
HOAN_THANH = "Hoàn thành"
DA_DONG = "Đã đóng"
DA_HUY = "Đã hủy"

TRANSITIONS = {
    MOI_TAO: {DA_LAP_LICH, DA_HUY},
    DA_LAP_LICH: {DA_PHAT_LENH, DA_HUY, DA_LAP_LICH},
    DA_PHAT_LENH: {DANG_SX},
    DANG_SX: {TAM_DUNG, HOAN_THANH},
    TAM_DUNG: {DANG_SX},
    HOAN_THANH: {DA_DONG},
    DA_DONG: set(),
    DA_HUY: set(),
}

RULES = {
    "FIFO": "Đến trước làm trước (ngày đặt)",
    "EDD": "Hạn giao sớm nhất trước",
    "SPT": "Thời gian gia công ngắn nhất trước",
}


def can_transition(cur, new):
    return new in TRANSITIONS.get(cur, set())


def change_status(ma_lsx, new, ts=None, conn=None):
    """Đổi trạng thái lệnh và ghi lịch sử."""
    ts = ts or now_str()

    def _run(c):
        row = c.execute(
            "SELECT trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?",
            (ma_lsx,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

        old = row["trang_thai"]
        if not can_transition(old, new):
            raise ValueError(f"Không thể chuyển trạng thái từ '{old}' sang '{new}'")

        c.execute(
            "UPDATE lenh_san_xuat SET trang_thai = ? WHERE ma_lsx = ?",
            (new, ma_lsx),
        )
        c.execute(
            """
            INSERT INTO lich_su_trang_thai
                (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem)
            VALUES (?, ?, ?, ?)
            """,
            (ma_lsx, old, new, ts),
        )

    if conn is not None:
        _run(conn)
    else:
        with transaction() as c:
            _run(c)


def new_order_code(day, conn):
    """Sinh mã LSX-yyMMdd-xx kế tiếp."""
    prefix = f"LSX-{to_dt(day):%y%m%d}-"
    rows = conn.execute(
        "SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx LIKE ?",
        (prefix + "%",),
    ).fetchall()

    nums = []
    for r in rows:
        try:
            nums.append(int(r["ma_lsx"].split("-")[-1]))
        except (ValueError, IndexError):
            continue

    return f"{prefix}{max(nums, default=0) + 1:02d}"


def create_work_order(ma_dh, ts=None):
    """Tạo lệnh sản xuất từ đơn hàng mới."""
    ts = ts or now_str()

    with transaction() as conn:
        order = conn.execute(
            """
            SELECT ma_dh, ma_san_pham, so_luong, trang_thai
            FROM don_hang
            WHERE ma_dh = ?
            """,
            (ma_dh,),
        ).fetchone()
        if order is None:
            raise ValueError(f"Không tìm thấy đơn hàng {ma_dh}")

        if str(order["trang_thai"]).strip().lower() != "mới":
            raise ValueError("Đơn hàng không ở trạng thái mới")

        existed = conn.execute(
            "SELECT ma_lsx FROM lenh_san_xuat WHERE ma_dh = ?",
            (ma_dh,),
        ).fetchone()
        if existed is not None:
            raise ValueError("Đơn hàng đã có lệnh sản xuất")

        ma_lsx = new_order_code(ts, conn)
        conn.execute(
            """
            INSERT INTO lenh_san_xuat (
                ma_lsx, ma_dh, ma_san_pham, so_luong_ke_hoach,
                trang_thai, uu_tien, ngay_tao
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (ma_lsx, ma_dh, order["ma_san_pham"], order["so_luong"], MOI_TAO, 0, ts),
        )
        conn.execute(
            "UPDATE don_hang SET trang_thai = 'đã lập lệnh' WHERE ma_dh = ?",
            (ma_dh,),
        )

    return ma_lsx


def get_routing(ma_san_pham):
    """Lấy quy trình sản xuất của sản phẩm."""
    return query_df(
        """
        SELECT *
        FROM quy_trinh
        WHERE ma_san_pham = ?
        ORDER BY thu_tu
        """,
        (ma_san_pham,),
    )


def material_requirements(ma_lsx):
    """Tính nhu cầu vật tư và so sánh với tồn kho."""
    order = query_df(
        """
        SELECT ma_san_pham, so_luong_ke_hoach
        FROM lenh_san_xuat
        WHERE ma_lsx = ?
        """,
        (ma_lsx,),
    )
    if order.empty:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

    ma_sp = order.iloc[0]["ma_san_pham"]
    quantity = float(order.iloc[0]["so_luong_ke_hoach"])

    result = query_df(
        """
        SELECT
            b.ma_vat_tu,
            v.ten_vat_tu,
            b.don_vi,
            b.dinh_muc,
            COALESCE(b.ty_le_hao_hut_pct, 0) AS ty_le_hao_hut_pct,
            COALESCE(k.ton_kho, 0) AS ton_kho
        FROM bom b
        JOIN vat_tu v ON v.ma_vat_tu = b.ma_vat_tu
        LEFT JOIN (
            SELECT ma_vat_tu, SUM(so_luong_con) AS ton_kho
            FROM lo_vat_tu
            GROUP BY ma_vat_tu
        ) k ON k.ma_vat_tu = b.ma_vat_tu
        WHERE b.ma_san_pham = ?
        ORDER BY b.ma_vat_tu
        """,
        (ma_sp,),
    )
    if result.empty:
        raise ValueError(f"Sản phẩm {ma_sp} chưa có định mức BOM")

    result["so_luong_ke_hoach"] = quantity
    result["can"] = (
        result["dinh_muc"]
        * (1 + result["ty_le_hao_hut_pct"] / 100)
        * quantity
    )
    result["thieu"] = (result["can"] - result["ton_kho"]).clip(lower=0)
    result["du"] = (result["ton_kho"] - result["can"]).clip(lower=0)
    result["du_dieu_kien"] = result["ton_kho"] >= result["can"]
    return result


# ---------- Điều độ FIFO / EDD / SPT ----------
def _load_orders():
    """Lấy các lệnh ở trạng thái Mới tạo hoặc Đã lập lịch."""
    return query_df(
        """
        SELECT
            l.ma_lsx,
            l.ma_dh,
            l.ma_san_pham,
            l.so_luong_ke_hoach,
            l.trang_thai,
            l.uu_tien,
            d.ngay_dat,
            d.ngay_giao
        FROM lenh_san_xuat l
        JOIN don_hang d ON d.ma_dh = l.ma_dh
        WHERE l.trang_thai IN (?, ?)
        ORDER BY d.ngay_dat, l.ma_lsx
        """,
        (MOI_TAO, DA_LAP_LICH),
    )


def _order_duration(ma_san_pham, quantity):
    """Tính tổng thời gian gia công + chuẩn bị của 1 lệnh trên cả dây chuyền."""
    routing = get_routing(ma_san_pham)
    total = 0.0
    for _, row in routing.iterrows():
        setup = float(row["thoi_gian_chuan_bi_phut"] or 0)
        proc = float(row["thoi_gian_chuan_phut"]) * quantity
        total += setup + proc
    return total


def _sort_orders(orders, rule):
    """Sắp xếp lệnh theo FIFO, EDD hoặc SPT."""
    if rule not in RULES:
        raise ValueError(f"Quy tắc điều độ không hợp lệ: {rule}")

    df = orders.copy()
    if df.empty:
        return df

    if rule == "FIFO":
        df = df.sort_values(["ngay_dat", "ma_lsx"], ascending=[True, True])
    elif rule == "EDD":
        df = df.sort_values(["ngay_giao", "ngay_dat", "ma_lsx"], ascending=[True, True, True])
    elif rule == "SPT":
        df["_tong_phut"] = df.apply(
            lambda r: _order_duration(r["ma_san_pham"], float(r["so_luong_ke_hoach"])),
            axis=1,
        )
        df = df.sort_values(["_tong_phut", "ngay_dat", "ma_lsx"], ascending=[True, True, True])
        df = df.drop(columns=["_tong_phut"])

    return df.reset_index(drop=True)


def schedule_orders(rule, start_day, orders=None):
    """Lập lịch flow shop cho các lệnh sản xuất."""
    if rule not in RULES:
        raise ValueError(f"Quy tắc điều độ không hợp lệ: {rule}")

    if orders is None:
        orders = _load_orders()

    if orders is None or orders.empty:
        return pd.DataFrame(), pd.DataFrame()

    ordered = _sort_orders(orders, rule)
    stations = query_df("SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")
    free = {st: 0.0 for st in stations["ma_tram"]}

    plan_rows = []
    summary_rows = []

    for order_idx, (_, order) in enumerate(ordered.iterrows(), start=1):
        ma_lsx = order["ma_lsx"]
        ma_sp = order["ma_san_pham"]
        qty = float(order["so_luong_ke_hoach"])

        routing = get_routing(ma_sp)
        if routing.empty:
            raise ValueError(f"Sản phẩm {ma_sp} chưa có quy trình")

        t = 0.0
        for _, op in routing.iterrows():
            st = op["ma_tram"]
            setup = float(op["thoi_gian_chuan_bi_phut"] or 0)
            proc = float(op["thoi_gian_chuan_phut"]) * qty
            duration = setup + proc

            start_min = max(t, free.get(st, 0.0))
            end_min = start_min + duration

            start_dt = work_minutes_to_dt(start_day, start_min)
            end_dt = work_minutes_to_dt(start_day, end_min)

            plan_rows.append({
                "ma_lsx": ma_lsx,
                "ma_san_pham": ma_sp,
                "ma_tram": st,
                "ten_cong_doan": op["ten_cong_doan"],
                "thu_tu": int(op["thu_tu"]),
                "thu_tu_lenh": order_idx,
                "so_luong": qty,
                "start_min": start_min,
                "end_min": end_min,
                "bat_dau": to_str(start_dt),
                "ket_thuc": to_str(end_dt),
            })

            free[st] = end_min
            t = end_min

        finish_min = t
        finish_dt = work_minutes_to_dt(start_day, finish_min)
        due_min = due_in_work_minutes(start_day, order["ngay_giao"])
        late_min = max(0.0, finish_min - due_min)

        summary_rows.append({
            "ma_lsx": ma_lsx,
            "ma_dh": order["ma_dh"],
            "ma_san_pham": ma_sp,
            "so_luong": qty,
            "ngay_giao": order["ngay_giao"],
            "ket_thuc": to_str(finish_dt),
            "ket_thuc_min": finish_min,
            "tre_phut": late_min,
            "so_lenh_tre": int(late_min > 0),
        })

    return pd.DataFrame(plan_rows), pd.DataFrame(summary_rows)


def compare_rules(start_day):
    """So sánh FIFO, EDD và SPT."""
    orders = _load_orders()
    rows = []

    for rule in ("FIFO", "EDD", "SPT"):
        _, summ = schedule_orders(rule, start_day, orders)
        if summ.empty:
            makespan = 0.0
            total_late = 0.0
            late_count = 0
        else:
            makespan = float(summ["ket_thuc_min"].max())
            total_late = float(summ["tre_phut"].sum())
            late_count = int(summ["so_lenh_tre"].sum())

        rows.append({
            "quy_tac": rule,
            "ten_quy_tac": RULES[rule],
            "makespan_phut": makespan,
            "tong_tre_phut": total_late,
            "so_lenh_tre": late_count,
        })

    return pd.DataFrame(rows)


def save_schedule(plan):
    """Lưu thời gian kế hoạch và chuyển lệnh sang Đã lập lịch."""
    if plan is None or plan.empty:
        return

    required = {"ma_lsx", "bat_dau", "ket_thuc"}
    if not required.issubset(plan.columns):
        raise ValueError("Bảng lịch thiếu các cột bắt buộc")

    with transaction() as conn:
        for ma_lsx, grp in plan.groupby("ma_lsx"):
            start_time = grp["bat_dau"].min()
            end_time = grp["ket_thuc"].max()
            priority = int(grp["thu_tu_lenh"].min()) if "thu_tu_lenh" in grp.columns else 0

            conn.execute(
                """
                UPDATE lenh_san_xuat
                SET bat_dau_kh = ?,
                    ket_thuc_kh = ?,
                    uu_tien = ?
                WHERE ma_lsx = ?
                """,
                (start_time, end_time, priority, ma_lsx),
            )
            change_status(ma_lsx, DA_LAP_LICH, conn=conn)


# ---------- Phân công & phát lệnh ----------
def eligible_workers(ma_tram, ma_ca=None):
    """Lấy công nhân có kỹ năng phù hợp với trạm."""
    sql = """
        SELECT
            n.ma_nv,
            n.ho_ten,
            n.ma_ca,
            k.muc_thanh_thao
        FROM nhan_vien n
        JOIN ky_nang k ON k.ma_nv = n.ma_nv
        WHERE k.ma_tram = ?
          AND n.vai_tro = 'công nhân'
    """
    params = [ma_tram]
    if ma_ca:
        sql += " AND n.ma_ca = ?"
        params.append(ma_ca)
    sql += " ORDER BY k.muc_thanh_thao DESC, n.ma_nv"
    return query_df(sql, tuple(params))


def assign_worker(ma_lsx, ma_tram, ma_nv, ma_ca, ngay):
    """Phân công công nhân có kỹ năng phù hợp."""
    with transaction() as conn:
        order = conn.execute(
            "SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?",
            (ma_lsx,),
        ).fetchone()
        if order is None:
            raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

        worker = conn.execute(
            """
            SELECT n.ma_nv
            FROM nhan_vien n
            JOIN ky_nang k ON k.ma_nv = n.ma_nv
            WHERE n.ma_nv = ?
              AND k.ma_tram = ?
              AND n.ma_ca = ?
              AND n.vai_tro = 'công nhân'
            """,
            (ma_nv, ma_tram, ma_ca),
        ).fetchone()
        if worker is None:
            raise ValueError(
                f"Nhân viên {ma_nv} không đủ kỹ năng tại trạm {ma_tram} hoặc không thuộc ca {ma_ca}"
            )

        conn.execute(
            """
            INSERT INTO phan_cong (ma_lsx, ma_tram, ma_nv, ma_ca, ngay)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(ma_lsx, ma_tram)
            DO UPDATE SET
                ma_nv = excluded.ma_nv,
                ma_ca = excluded.ma_ca,
                ngay = excluded.ngay
            """,
            (ma_lsx, ma_tram, ma_nv, ma_ca, ngay),
        )


def auto_assign(ma_lsx, ma_ca, ngay):
    """Tự động chọn công nhân thành thạo nhất cho từng trạm."""
    order = query_df(
        "SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )
    if order.empty:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

    routing = get_routing(order.iloc[0]["ma_san_pham"])
    assigned = []

    for station in routing["ma_tram"]:
        workers = eligible_workers(station, ma_ca)
        if workers.empty:
            raise ValueError(f"Không có công nhân phù hợp tại trạm {station}, ca {ma_ca}")

        worker = workers.iloc[0]
        assign_worker(ma_lsx, station, worker["ma_nv"], ma_ca, ngay)
        assigned.append({
            "ma_lsx": ma_lsx,
            "ma_tram": station,
            "ma_nv": worker["ma_nv"],
            "ma_ca": ma_ca,
            "ngay": ngay,
        })

    return pd.DataFrame(assigned)


def release_order(ma_lsx, ts=None):
    """Phát lệnh khi đủ vật tư và đã phân công đủ các trạm."""
    ts = ts or now_str()

    order = query_df(
        "SELECT ma_san_pham, trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )
    if order.empty:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

    if order.iloc[0]["trang_thai"] != DA_LAP_LICH:
        raise ValueError("Lệnh phải được lập lịch trước khi phát lệnh")

    requirements = material_requirements(ma_lsx)
    if not requirements.empty and (requirements["thieu"] > 0).any():
        raise ValueError("Không đủ vật tư để phát lệnh sản xuất")

    routing = get_routing(order.iloc[0]["ma_san_pham"])
    assignments = query_df(
        "SELECT ma_tram FROM phan_cong WHERE ma_lsx = ?",
        (ma_lsx,),
    )

    if not set(routing["ma_tram"]).issubset(set(assignments["ma_tram"])):
        raise ValueError("Chưa phân công đủ công nhân cho các trạm")

    change_status(ma_lsx, DA_PHAT_LENH, ts=ts)
    