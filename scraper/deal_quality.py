"""Indicadores descriptivos de ofertas ya seleccionadas."""

LABELS = {
    "minimo_historico": "Mínimo histórico",
    "bajada_verificada": "Bajada verificada",
    "precio_publicado": "Precio anterior publicado",
}


def indicators(prices, price, basis, discount):
    """Cada cambio registrado pesa igual, independientemente de su duración."""
    n = len(prices)
    low = n >= 2 and price <= min(prices) + 0.001
    verified = basis == "historial"
    quality = "bajada_verificada" if verified else "precio_publicado"
    if low:
        quality = "minimo_historico"

    penalty = 0
    if basis == "precio anterior publicado" and discount >= 40:
        penalty -= 12
        if discount >= 55:
            penalty -= 8
    if discount >= 60 and not low:
        penalty -= 6

    parts = dict(depth=40 * min(discount, 50) / 50,
                 evidence=30 if verified else 12,
                 low=18 if low else 0,
                 hist=min(n, 6) if n >= 2 else 0,
                 sanity=penalty)
    result = dict(hist_obs=n, quality=quality, quality_label=LABELS[quality],
                  at_low=low, score=max(0, min(100, round(sum(parts.values())))),
                  score_parts={k: round(v, 1) for k, v in parts.items()})
    if quality == "bajada_verificada" and n >= 2 and prices[-2] <= price:
        result["quality_label"] = "Bajo la mediana"
    if n >= 2:
        result.update(hist_min=min(prices), hist_avg=round(sum(prices) / n, 2),
                      hist_max=max(prices), hist_n=n,
                      spark=[round(p, 2) for p in prices[-24:]])
    return result
