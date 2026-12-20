import json, aiohttp
from fastapi import FastAPI

app = FastAPI()

with open("collections.json", "r", encoding="utf-8") as f:
    COLLECTIONS = json.load(f)

@app.get("/api/fragment/gifts")
async def get_fragment_gifts():
    items = []
    async with aiohttp.ClientSession() as session:
        for cid, cfg in COLLECTIONS.items():
            if not cfg.get("enabled_in_gacha"):
                continue
            addr = cfg["address"]
            url = f"https://tonapi.io/v2/nfts/collections/{addr}/items?limit=8"
            async with session.get(url) as r:
                if r.status != 200:
                    print(f"Ошибка TonAPI для {cid}: {r.status}")
                    continue
                data = await r.json()
            for nft in data.get("nft_items", []):
                meta = nft.get("metadata", {})
                items.append({
                    "id": nft["address"],
                    "collection": cid,
                    "collection_name": cfg["name"],
                    "name": meta.get("name", "NFT"),
                    "image": meta.get("image", ""),
                    "stars": cfg["stars"],
                    "locked": cfg["stars"] >= 100
                })
    return items
