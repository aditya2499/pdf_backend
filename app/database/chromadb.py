# from tkinter import SE
from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.utils import embedding_functions
from chromadb.config import Settings

vdb_client = chromadb.Client(settings=Settings(
    persist_directory="./chroma_db",  # Path where data will be stored
    is_persistent=True,
    # chroma_db_impl="duckdb+parquet"
))
embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
chroma_embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")

def get_or_create_collection(name):
    return vdb_client.get_or_create_collection(name=name, embedding_function=chroma_embed_fn)