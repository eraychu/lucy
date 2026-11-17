// Animasyon yardımcıları: kare hızından bağımsız yumuşatma ve akıcı pseudo-gürültü.
export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// Üstel sönümleme: lambda büyüdükçe hedefe daha hızlı yaklaşır (dt'den bağımsız).
export const damp = (cur, target, lambda, dt) => cur + (target - cur) * (1 - Math.exp(-lambda * dt));

export const rand = (a, b) => a + Math.random() * (b - a);

// [-1, 1] aralığında yavaş, tekrar etmeyen hissi veren akıcı gürültü.
export function noise(t, seed = 0) {
  const s = seed * 12.9898;
  return (
    Math.sin(t * 1.0 + s) * 0.5 +
    Math.sin(t * 2.31 + s * 1.7) * 0.3 +
    Math.sin(t * 0.37 + s * 2.9) * 0.2
  );
}

// 0..1..0 çan eğrisi (jest zarfı için).
export function bell(p) {
  if (p <= 0 || p >= 1) return 0;
  return Math.pow(Math.sin(Math.PI * p), 0.8);
}

export function dampVec(cur, target, lambda, dt) {
  const k = 1 - Math.exp(-lambda * dt);
  cur[0] += (target[0] - cur[0]) * k;
  cur[1] += (target[1] - cur[1]) * k;
  cur[2] += (target[2] - cur[2]) * k;
  return cur;
}
