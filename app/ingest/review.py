from decimal import Decimal, InvalidOperation


def approve(conn, fact_id: int, reviewer: str, value: str | None = None) -> dict:
    if not reviewer.strip():
        raise ValueError("Tên người duyệt không được rỗng")
    new_value = None
    if value is not None:
        try:
            new_value = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("Giá trị sửa phải là số thập phân") from exc
        if not new_value.is_finite() or abs(new_value) >= Decimal("1e30"):
            raise ValueError("Giá trị sửa phải hữu hạn và nhỏ hơn 10^30 VND")
    with conn.transaction():
        row = conn.execute("SELECT id, value_vnd FROM facts WHERE id=%s AND status='pending' FOR UPDATE", (fact_id,)).fetchone()
        if row is None:
            raise ValueError("Không tìm thấy dòng đang chờ duyệt")
        old_value = row["value_vnd"]
        final_value = old_value if new_value is None else new_value
        conn.execute("UPDATE facts SET status='approved', value_vnd=%s WHERE id=%s", (final_value, fact_id))
        conn.execute("INSERT INTO reviews (fact_id, reviewer, old_value_vnd, new_value_vnd) VALUES (%s, %s, %s, %s)", (fact_id, reviewer.strip(), old_value, final_value))
    return {"id": fact_id, "old_value_vnd": old_value, "new_value_vnd": final_value}
