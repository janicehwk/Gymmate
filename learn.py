
exercise_by_machine = {
    "smith machine": "smith_squat",
    "smith machine (angled)": "smith_squat",
    "smith machine (vertical)": "smith_squat",
}

def get_lesson(machine, playbook):
    machine_name = machine.strip().casefold()
    exercise = exercise_by_machine.get(machine_name)
    return playbook.get(exercise)

def learn_machine(machine, question, playbook, embedding_model, client):
    # Find the playbook entry for the selected machine.
    lesson = get_lesson(machine, playbook)

    if lesson is None:
        return None, None

    # Prepare one passage for filming and one for each coaching cue.
    source = "Draft Founder Playbook / Smith machine squat"
    passages = [f"[{source}] Filming: {lesson['film']}"]

    for check in lesson["checks"]:
        passages.append(f"[{source}] {check['name']}: {check['cue']}")

    # Use MiniLM to find the passage that best matches the question.
    passage_vectors = embedding_model.encode(
        passages,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    question_vector = embedding_model.encode(
        question,
        normalize_embeddings=True,
        show_progress_bar=False,
    )

    scores = passage_vectors @ question_vector
    best_index = scores.argmax()
    evidence = passages[best_index]

    # Ask DeepSeek to answer using the retrieved passage.
    response = client.chat.completions.create(
        model="deepseek-flash",
        messages=[
            {
                "role": "system",
                "content": (
                    "Answer in English using only the supplied passage. "
                    "Cite the draft playbook. If the passage does not answer "
                    "the question, explain what information is missing."
                ),
            },
            {
                "role": "user",
                "content": f"Question: {question}\n\nPassage:\n{evidence}",
            },
        ],
    )

    answer = response.choices[0].message.content
    return answer, evidence
