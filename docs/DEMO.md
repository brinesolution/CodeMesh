# Classroom demo

Start Ollama, run `.\scripts\dev.ps1` in the project folder, then open `http://127.0.0.1:5173`. The header shows a green dot and "Ready" when everything is available.

1. Conversation — “Explain cloud computing to a first-year engineering student.” → Conversation Expert.
2. Conversation — “Summarize the benefits and drawbacks of remote work.” → Conversation Expert.
3. STEM — “A 5 kg body experiences a force of 20 N. Find its acceleration.” → Math & Science Expert.
4. STEM — “Explain why increasing temperature generally increases reaction rate.” → Math & Science Expert.
5. Coding — “Write merge sort in Java.” → Coding Expert.
6. Coding — “Create a responsive login form using HTML and CSS.” → Coding Expert.

Keep Auto selected and open the line under an answer ("Chosen by Auto, ...") to show how the expert was picked. If the router picks the wrong one, choose the expert yourself below the text box. If the header says "Ollama offline", run `ollama serve`; the page reconnects by itself.

## Showing the memory

1. In a new chat write: "I'm building a habit tracker called Streakly. We decided to use PostgreSQL."
2. Ask two or three other questions, then: "Which database did we choose?"
3. Open **Context Mesh**. Select the PostgreSQL note on the map to see the message it came from, and correct or forget it there.
4. Open **System**, then **Memory**, to see and change the same notes as a list.

The sun, screen, and moon buttons in the header switch between the light theme, the theme of the computer, and the dark theme.

