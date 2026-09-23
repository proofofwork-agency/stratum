"""Cost sensitivity of recomputed token components (from raw events) to cache pricing.
Units relative to input price = 1. GLM-5.3-Flash catalog: cacheRead 0.2, output 3.333 (0.15/0.03/0.50 $/M)."""
data = {  # arm: (input, output, cacheRead)  -- recomputed from raw events by c1/c2/c5/c7/c8 scripts
    "C7 virtualize-v2 21t": ((53407, 770, 1214464), (15150, 729, 449600)),
    "C8 coding probe 2t": ((13358, 209, 24896), (3512, 233, 14848)),
    "C1 v16 mixed 5t": ((9472, 1574, 143488), (13627, 2158, 26880)),
    "C2 v20 structural 8t": ((14155, 3102, 148608), (24620, 3552, 36928)),
    "C5a shake 21t": ((57747, 721, 1209152), (186868, 782, 701824)),
    "C5b reset read 21t": ((57772, 675, 1209088), (61849, 776, 188160)),
    "C5c reset struct 8t": ((14298, 3081, 142272), (17212, 5302, 150080)),
}
models = {"GLM catalog (cr=0.2,out=3.33)": (0.2, 10 / 3), "cache 90% off (cr=0.1,out=5)": (0.1, 5.0),
          "no cache discount (cr=1,out=5)": (1.0, 5.0)}
print(f"{'experiment':24s} " + " | ".join(f"{m:32s}" for m in models) + " | total-processed | uncached in+out")
for k, (a, b) in data.items():
    cells = []
    for m, (cr, ro) in models.items():
        ca = a[0] + ro * a[1] + cr * a[2]
        cb = b[0] + ro * b[1] + cr * b[2]
        cells.append(f"{100 * (cb - ca) / ca:+8.1f}%".ljust(32))
    tp = 100 * (sum(b) - sum(a)) / sum(a)
    un = 100 * ((b[0] + b[1]) - (a[0] + a[1])) / (a[0] + a[1])
    print(f"{k:24s} " + " | ".join(cells) + f" | {tp:+8.1f}% | {un:+8.1f}%")
