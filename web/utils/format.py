def fmt_num(v, fmt="{:,.0f}"):
    return "—" if v is None else fmt.format(v).replace(",", ".")