
def ask_gym(question, embedding_model, document_vectors,
            documents, client, instructions):

    # Find the two most relevant records.
    question_vector = embedding_model.encode(
        question,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    scores = document_vectors @ question_vector
    top_indices = scores.argsort()[::-1][:2]

    selected_records = []
    for index in top_indices:
        selected_records.append(documents[index])

    context = "\n\n".join(selected_records)

    # Generate an answer using the selected records.
    response = client.chat.completions.create(
        model="deepseek-reasoner",
        messages=[
            {"role": "system", "content": instructions},
            {
                "role": "user",
                "content": f"Question: {question}\n\nGym records:\n{context}",
            },
        ],
    )

    answer = response.choices[0].message.content
    return answer, context
