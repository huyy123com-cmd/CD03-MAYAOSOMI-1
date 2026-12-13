
"""M3 - Thực thi sản xuất, theo dõi WIP và truy xuất."""

from datetime import datetime

import streamlit as st

from db.database import query_df
from services import execution as X
from services import planning as P
from simulator import station_sim as S
from ui import require_role, show_error


st.set_page_config(
    page_title="M3 - Theo dõi WIP | M4 - Thực thi công đoạn",
    layout="wide"
)

require_role("Tổ trưởng ca", "Công nhân vận hành")

st.title("M3 – Theo dõi WIP, truy xuất | M4 – Thực thi công đoạn")
st.caption("Đề tài CD03 - Xưởng may áo sơ mi")

# =========================================================
# 1. MÔ PHỎNG SẢN XUẤT
# =========================================================

st.header("1. Mô phỏng thực thi sản xuất")

col1, col2 = st.columns(2)

with col1:
    start_ts = st.text_input(
        "Thời điểm bắt đầu",
        value=datetime.now().replace(microsecond=0).strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
    )

with col2:
    seed = st.number_input(
        "Hạt giống mô phỏng",
        min_value=0,
        max_value=999999,
        value=42,
        step=1,
    )

if st.button("Chạy mô phỏng các lệnh đã phát", type="primary"):
    try:
        datetime.strptime(start_ts, "%Y-%m-%d %H:%M:%S")

        with st.spinner("Đang mô phỏng sản xuất..."):
            result = show_error(
                S.simulate_released,
                start_ts,
                int(seed),
            )

        if result is not None:
            if not result:
                st.info("Không có lệnh nào ở trạng thái Đã phát lệnh.")
            else:
                st.success("Đã hoàn thành mô phỏng các lệnh được xử lý.")

                rows = []
                for ma_lsx, events in result.items():
                    for event in events:
                        rows.append(event)

                if rows:
                    st.dataframe(
                        rows,
                        use_container_width=True,
                        hide_index=True,
                    )

    except ValueError as e:
        st.error(str(e))


st.divider()

# =========================================================
# 2. THEO DÕI WIP
# =========================================================

st.header("2. Theo dõi WIP")

wip = X.wip_status()

if wip.empty:
    st.info("Hiện chưa có lệnh đang sản xuất.")
else:
    st.dataframe(
        wip,
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "WIP gồm các lệnh đã phát lệnh hoặc đang sản xuất."
    )


st.divider()

# =========================================================
# 3. BẮT ĐẦU CÔNG ĐOẠN
# =========================================================

st.header("3. Bắt đầu công đoạn")

orders = query_df(
    """
    SELECT ma_lsx, ma_dh, ma_san_pham,
           so_luong_ke_hoach, trang_thai
    FROM lenh_san_xuat
    WHERE trang_thai IN (?, ?)
    ORDER BY ma_lsx
    """,
    (P.DA_PHAT_LENH, P.DANG_SX),
)

if orders.empty:
    st.info("Không có lệnh phù hợp để thực hiện công đoạn.")
else:
    order_codes = orders["ma_lsx"].tolist()

    selected_order = st.selectbox(
        "Chọn lệnh sản xuất",
        order_codes,
        key="m3_start_order",
    )

    next_station = X.next_station(selected_order)

    if next_station is None:
        st.success("Lệnh đã hoàn thành tất cả công đoạn.")
    else:
        incoming = X.input_quantity(
            selected_order,
            next_station,
        )

        st.write(f"**Trạm tiếp theo:** {next_station}")
        st.write(f"**Số lượng đầu vào:** {incoming}")

        if st.button("Bắt đầu công đoạn", key="m3_start_button"):
            result = show_error(
                X.start_operation,
                selected_order,
                next_station,
            )

            if result is not None:
                st.success(
                    f"Đã bắt đầu công đoạn {next_station} "
                    f"cho lệnh {selected_order}."
                )
                st.rerun()


st.divider()

# =========================================================
# 4. KẾT THÚC CÔNG ĐOẠN
# =========================================================

st.header("4. Kết thúc công đoạn")

active_logs = query_df(
    """
    SELECT
        n.id,
        n.ma_lsx,
        n.ma_tram,
        n.ma_nv,
        n.thoi_diem_bat_dau,
        l.so_luong_ke_hoach
    FROM nhat_ky_cong_doan n
    JOIN lenh_san_xuat l ON l.ma_lsx = n.ma_lsx
    WHERE n.thoi_diem_ket_thuc IS NULL
    ORDER BY n.id
    """
)

if active_logs.empty:
    st.info("Hiện không có công đoạn đang thực hiện.")
else:
    active_logs["lua_chon"] = (
        active_logs["ma_lsx"].astype(str)
        + " - "
        + active_logs["ma_tram"].astype(str)
        + " - Nhật ký "
        + active_logs["id"].astype(str)
    )

    selected_label = st.selectbox(
        "Chọn công đoạn đang thực hiện",
        active_logs["lua_chon"].tolist(),
        key="m3_finish_log",
    )

    selected_log = active_logs[
        active_logs["lua_chon"] == selected_label
    ].iloc[0]

    log_id = int(selected_log["id"])

    incoming = X.input_quantity(
        selected_log["ma_lsx"],
        selected_log["ma_tram"],
    )

    st.write(f"**Lệnh:** {selected_log['ma_lsx']}")
    st.write(f"**Trạm:** {selected_log['ma_tram']}")
    st.write(f"**Số lượng đầu vào:** {incoming}")

    col1, col2 = st.columns(2)

    with col1:
        good_qty = st.number_input(
            "Số lượng đạt",
            min_value=0,
            max_value=int(incoming),
            value=int(incoming),
            step=1,
            key="m3_good_qty",
        )

    with col2:
        defect_qty = st.number_input(
            "Số lượng lỗi",
            min_value=0,
            max_value=int(incoming),
            value=0,
            step=1,
            key="m3_defect_qty",
        )

    if st.button("Xác nhận kết thúc công đoạn"):
        if good_qty + defect_qty > incoming:
            st.error(
                "Tổng số lượng đạt và lỗi không được vượt số lượng đầu vào."
            )
        else:
            result = show_error(
                X.finish_operation,
                log_id,
                int(good_qty),
                int(defect_qty),
            )

            if result:
                st.success("Đã ghi nhận kết quả công đoạn.")
                st.rerun()


st.divider()

# =========================================================
# 5. TRUY XUẤT THEO LỆNH VÀ THEO LÔ VẬT TƯ
# =========================================================

st.header("5. Truy xuất nguồn gốc")

tab_order, tab_lot = st.tabs([
    "Truy xuất theo lệnh sản xuất",
    "Truy xuất theo lô vật tư",
])

with tab_order:
    all_orders = query_df(
        """
        SELECT ma_lsx
        FROM lenh_san_xuat
        ORDER BY ma_lsx
        """
    )

    if all_orders.empty:
        st.info("Chưa có lệnh sản xuất.")
    else:
        trace_order_code = st.selectbox(
            "Chọn lệnh cần truy xuất",
            all_orders["ma_lsx"].tolist(),
            key="m3_trace_order",
        )

        if st.button("Tra cứu lệnh"):
            result = show_error(
                X.trace_order,
                trace_order_code,
            )

            if result is not None:
                st.subheader("Thông tin lệnh")
                st.dataframe(
                    result["lenh"],
                    use_container_width=True,
                    hide_index=True,
                )

                st.subheader("Lịch sử công đoạn")
                st.dataframe(
                    result["cong_doan"],
                    use_container_width=True,
                    hide_index=True,
                )

                st.subheader("Lịch sử giao dịch vật tư")
                st.dataframe(
                    result["vat_tu"],
                    use_container_width=True,
                    hide_index=True,
                )

with tab_lot:
    lots = query_df(
        """
        SELECT ma_lo, ma_vat_tu, ngay_nhap
        FROM lo_vat_tu
        ORDER BY ngay_nhap, ma_lo
        """
    )

    if lots.empty:
        st.info("Chưa có lô vật tư.")
    else:
        lot_codes = lots["ma_lo"].tolist()

        selected_lot = st.selectbox(
            "Chọn lô vật tư",
            lot_codes,
            key="m3_trace_lot",
        )

        if st.button("Truy xuất lô vật tư"):
            result = show_error(
                X.trace_lot,
                selected_lot,
            )

            if result is not None:
                if result.empty:
                    st.warning(
                        "Lô vật tư này chưa có giao dịch xuất cho lệnh sản xuất."
                    )
                else:
                    st.dataframe(
                        result,
                        use_container_width=True,
                        hide_index=True,
                    )
