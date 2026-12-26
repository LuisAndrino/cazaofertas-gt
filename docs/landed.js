window.CZLanded = {
  estimate({usd, rate, shippingUsd, daiPct, iva}) {
    const subtotalUsd = usd + shippingUsd;
    const daiUsd = subtotalUsd * daiPct / 100;
    const ivaUsd = iva ? (subtotalUsd + daiUsd) * 0.12 : 0;
    const totalUsd = subtotalUsd + daiUsd + ivaUsd;
    const amounts = {subtotalUsd, daiUsd, ivaUsd, totalUsd, totalGtq: totalUsd * rate};
    // Mantener precisión hasta la conversión final.
    for (const key in amounts) {
      const n = amounts[key];
      amounts[key] = Math.round((n + n * Number.EPSILON) * 100) / 100;
    }
    return amounts;
  }
};
