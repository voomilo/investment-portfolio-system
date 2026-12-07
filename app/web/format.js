// Financial display keeps Decimal strings exact; Number is reserved for chart ratios.
export const escapeHtml = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (char) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[char],
  );

export function formatNumber(value, minimum = 2, maximum = 8) {
  let text = String(value ?? "0");
  const scientific = text.match(/^(-?)(\d+)(?:\.(\d*))?[eE]([+-]?\d+)$/);
  if (scientific) {
    const digits = scientific[2] + (scientific[3] || "");
    const point = scientific[2].length + Number(scientific[4]);
    if (!Number.isSafeInteger(point) || Math.abs(point) > 100) return "—";
    text =
      scientific[1] +
      (point <= 0
        ? "0." + "0".repeat(-point) + digits
        : point >= digits.length
          ? digits + "0".repeat(point - digits.length)
          : digits.slice(0, point) + "." + digits.slice(point));
  }
  const match = text.match(/^(-?)(\d+)(?:\.(\d+))?$/);
  if (!match) return "—";
  const fraction = (match[3] || "")
    .slice(0, maximum)
    .replace(/0+$/, "")
    .padEnd(minimum, "0");
  return (
    match[1] +
    BigInt(match[2]).toLocaleString("ru-RU") +
    (fraction ? "," + fraction : "")
  );
}
