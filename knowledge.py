import pandas as pd
from sentence_transformers import SentenceTransformer


def load_knowledge(path):
    # Read the branch records.
    gyms = pd.read_excel(path, sheet_name="Central")
    gyms = gyms.fillna("Not listed")

    # Turn each branch into a text document.
    documents = []

    for index, row in gyms.iterrows():
        document = f"Source: Central worksheet, Excel row {index + 2}\n"

        for column in gyms.columns:
            document += f"{column}: {row[column]}\n"

        documents.append(document)

    # Convert the documents into vectors.
    embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

    document_vectors = embedding_model.encode(
        documents,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    return documents, document_vectors, embedding_model
