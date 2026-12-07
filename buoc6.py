from services.planning import (
    change_status, MOI_TAO, DA_LAP_LICH, DA_PHAT_LENH,
    DANG_SX, TAM_DUNG, HOAN_THANH, DA_DONG, DA_HUY
)

ts = "2026-11-09 08:00:00"
for tt in [MOI_TAO, DA_LAP_LICH, DA_PHAT_LENH, DANG_SX, TAM_DUNG, HOAN_THANH, DA_DONG, DA_HUY]:
    try:
        change_status("LSX-261109-08", tt, ts)
        print(f"CANH BAO: chuyen duoc sang '{tt}'")
    except ValueError as err:
        print(f"Bi chan khi chuyen sang '{tt}': {err}")
