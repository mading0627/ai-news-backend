import time
t0=time.perf_counter()
try:
    import chromadb
    c = chromadb.PersistentClient(path="./.data/chroma_probe")
    col = c.get_or_create_collection("probe")
    col.add(documents=["抖音的推荐算法会根据完播率调整流量"], ids=["a"])
    r = col.query(query_texts=["推荐算法看重什么"], n_results=1)
    print("CHROMA OK", round(time.perf_counter()-t0,1), "s")
    print("dist:", r["distances"][0][:1], "doc:", r["documents"][0][0][:30])
except Exception as e:
    print("CHROMA FAIL", type(e).__name__, str(e)[:400])
