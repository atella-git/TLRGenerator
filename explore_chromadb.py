import chromadb
c = chromadb.PersistentClient("C:\\Users\\tella\\OneDrive\\Desktop\\StevensCourse3\\tlr_generator\\.chroma\\auto")
for col in c.list_collections():
    print(col.name, col.count(), col.metadata)
    r = col.get(limit=3, include=["documents", "metadatas", "embeddings"])
    print(r["ids"], r["metadatas"], r["documents"][0][:200], len(r["embeddings"][0]))
