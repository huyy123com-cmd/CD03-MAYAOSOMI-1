
"""M6 Thiết bị, dừng máy và OEE."""

from datetime import date, datetime, time
import pandas as pd
import streamlit as st

from db.database import query_df
from services import equipment as E
from ui import require_role, show_error

st.set_page_config(page_title="Thiết bị, OEE", layout="wide")
require_role("Tổ trưởng ca")

st.title("M6 – Thiết bị, dừng máy và OEE")

# -------------------- 1. Ghi nhận dừng máy --------------------

st.subheader("1. Ghi nhận dừng máy")

devices = query_df(
    "SELECT ma_tb, ten_tb FROM thiet_bi ORDER BY ma_tb"
)

reasons = query_df(
    """
    SELECT ma_nguyen_nhan, ten
    FROM nguyen_nhan_dung
    ORDER BY ma_nguyen_nhan
    """
)

if devices.empty:
    st.warning("Chưa có dữ liệu thiết bị.")
elif reasons.empty:
    st.warning("Chưa có danh mục nguyên nhân dừng máy.")
else:
    with st.form("form_dung_may"):
        device_options = {
            f"{r.ma_tb} - {r.ten_tb}": r.ma_tb
            for r in devices.itertuples()
        }
        reason_options = {
            f"{r.ma_nguyen_nhan} - {r.ten}": r.ma_nguyen_nhan
            for r in reasons.itertuples()
        }

        c1, c2 = st.columns(2)

        with c1:
            selected_device = st.selectbox(
                "Thiết bị",
                list(device_options.keys())
            )
            start_date = st.date_input(
                "Ngày bắt đầu",
                value=date.today(),
                key="downtime_start_date"
            )
            start_time = st.time_input(
                "Giờ bắt đầu",
                value=time(8, 0),
                key="downtime_start_time"
            )

        with c2:
            selected_reason = st.selectbox(
                "Nguyên nhân dừng",
                list(reason_options.keys())
            )
            end_date = st.date_input(
                "Ngày kết thúc",
                value=date.today(),
                key="downtime_end_date"
            )
            end_time = st.time_input(
                "Giờ kết thúc",
                value=time(8, 30),
                key="downtime_end_time"
            )

        note = st.text_input("Ghi chú")
        save_downtime = st.form_submit_button(
            "Lưu ghi nhận dừng máy",
            type="primary"
        )

    if save_downtime:
        start_dt = datetime.combine(start_date, start_time)
        end_dt = datetime.combine(end_date, end_time)

        result = show_error(
            E.record_downtime,
            device_options[selected_device],
            start_dt,
            end_dt,
            reason_options[selected_reason],
            ghi_chu=note
        )

        if result is not None:
            st.success("Đã ghi nhận thời gian dừng máy.")
        elif result is True:
            st.success("Đã ghi nhận thời gian dừng máy.")

st.divider()

# -------------------- 2. Tính OEE --------------------

st.subheader("2. Phân tích hiệu suất thiết bị (OEE)")

default_start, default_end = E.production_window()

if default_start and default_end:
    default_start_dt = pd.to_datetime(default_start).to_pydatetime()
    default_end_dt = pd.to_datetime(default_end).to_pydatetime()
else:
    default_start_dt = datetime.combine(date.today(), time(6, 0))
    default_end_dt = datetime.combine(date.today(), time(22, 0))

c1, c2 = st.columns(2)

with c1:
    date_from = st.date_input(
        "Từ ngày",
        value=default_start_dt.date(),
        key="oee_date_from"
    )
    time_from = st.time_input(
        "Từ giờ",
        value=default_start_dt.time(),
        key="oee_time_from"
    )

with c2:
    date_to = st.date_input(
        "Đến ngày",
        value=default_end_dt.date(),
        key="oee_date_to"
    )
    time_to = st.time_input(
        "Đến giờ",
        value=default_end_dt.time(),
        key="oee_time_to"
    )

from_dt = datetime.combine(date_from, time_from)
to_dt = datetime.combine(date_to, time_to)

if st.button("Tính OEE", type="primary"):
    oee_data = show_error(E.oee_all, from_dt, to_dt)

    if isinstance(oee_data, pd.DataFrame):
        st.session_state["m6_oee_data"] = oee_data

oee_data = st.session_state.get("m6_oee_data")

if isinstance(oee_data, pd.DataFrame):
    if oee_data.empty:
        st.info("Chưa có dữ liệu OEE.")
    else:
        st.dataframe(
            oee_data.style.format({
                "ke_hoach_phut": "{:.1f}",
                "dung_phut": "{:.1f}",
                "A": "{:.1%}",
                "P": "{:.1%}",
                "Q": "{:.1%}",
                "OEE": "{:.1%}"
            }),
            use_container_width=True,
            hide_index=True
        )

        chart = oee_data.set_index("ma_tram")[
            ["A", "P", "Q", "OEE"]
        ] * 100

        st.markdown("**Biểu đồ so sánh A, P, Q và OEE theo trạm (%)**")
        st.bar_chart(chart, use_container_width=True)

st.divider()

# -------------------- 3. Tổng hợp dừng máy --------------------

st.subheader("3. Tổng hợp thời gian dừng máy")

downtime = show_error(E.downtime_summary)

if isinstance(downtime, pd.DataFrame):
    if downtime.empty:
        st.info("Chưa có dữ liệu dừng máy.")
    else:
        st.dataframe(
            downtime,
            use_container_width=True,
            hide_index=True
        )

        chart_downtime = downtime.pivot_table(
            index="ma_tram",
            columns="ten",
            values="phut",
            aggfunc="sum",
            fill_value=0
        )

        st.markdown("**Biểu đồ thời gian dừng theo trạm và nguyên nhân (phút)**")
        st.bar_chart(chart_downtime, use_container_width=True)
