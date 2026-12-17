import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import accounts
import app
from fastapi.testclient import TestClient


class Workflow(unittest.TestCase):
    def test_authenticated_upload_chat_review_and_pdf(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(app, "DATA", Path(directory)):
            salt = "a" * 32
            with app.db() as conn:
                conn.execute("CREATE TABLE studies(id TEXT PRIMARY KEY, kind TEXT, organ TEXT, created TEXT, status TEXT, source TEXT, findings TEXT, report TEXT, error TEXT)")
                conn.execute("CREATE TABLE users(name TEXT PRIMARY KEY, salt TEXT, digest TEXT, role TEXT)")
                conn.execute("CREATE TABLE sessions(token TEXT PRIMARY KEY, name TEXT, expires INTEGER)")
                conn.execute("CREATE TABLE owners(study TEXT PRIMARY KEY, name TEXT)")
                conn.execute("CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                conn.execute("CREATE TABLE chats(id TEXT PRIMARY KEY, owner TEXT, title TEXT, created TEXT, updated TEXT)")
                conn.execute("CREATE TABLE chat_messages(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT, role TEXT, content TEXT, created TEXT)")
                conn.execute(
                    "INSERT INTO users VALUES(?,?,?,?)",
                    ("reviewer", salt, accounts.digest("test-password", salt), "doctor"),
                )

            with TestClient(app.app) as client:
                page = client.get("/")
                script = client.get("/features.js")
                self.assertEqual(page.status_code, 200)
                self.assertIn("charset=utf-8", page.headers["content-type"])
                self.assertIn("charset=utf-8", script.headers["content-type"])
                self.assertIn("Шинжилгээ".encode("utf-8"), page.content)

                upload = {"kind": "xray"}
                image = {"file": ("test.jpg", b"test")}
                self.assertEqual(client.post("/api/studies", data=upload, files=image).status_code, 401)
                self.assertEqual(
                    client.post("/api/login", data={"name": "reviewer", "password": "test-password"}).status_code,
                    200,
                )

                with patch.object(app.pool, "submit"):
                    response = client.post("/api/studies", data=upload, files=image)
                self.assertEqual(response.status_code, 200, response.text)
                study_id = response.json()["id"]
                self.assertEqual(
                    client.post(f"/api/studies/{study_id}/genai", data={"question": "test"}).status_code,
                    409,
                )
                app.update(study_id, status="review", findings="[]")

                chat = client.post("/api/chats", json={"title": "workflow"}).json()
                with patch.object(app.genai, "generate", return_value="Same language answer"):
                    message = client.post(
                        f"/api/chats/{chat['id']}/messages",
                        json={"message": "Explain this", "study_id": study_id},
                    )
                self.assertEqual(message.status_code, 200, message.text)
                self.assertEqual(message.json()["answer"], "Same language answer")
                self.assertEqual(len(client.get(f"/api/chats/{chat['id']}").json()["messages"]), 2)

                with patch.object(app.genai, "stream", return_value=iter(["First ", "second"])):
                    streamed = client.post(
                        f"/api/chats/{chat['id']}/stream",
                        json={"message": "Reply as I write", "study_id": study_id},
                    )
                self.assertEqual(streamed.status_code, 200, streamed.text)
                self.assertIn('"token": "First "', streamed.text)
                self.assertIn('"token": "second"', streamed.text)
                self.assertEqual(len(client.get(f"/api/chats/{chat['id']}").json()["messages"]), 4)

                with patch.object(app.genai, "generate", return_value="TEST ONLY"):
                    response = client.post(
                        f"/api/studies/{study_id}/genai", data={"question": "test"}
                    )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["answer"], "TEST ONLY")
                self.assertEqual(app.get(study_id)["genai_summary"], "TEST ONLY")

                pdf = client.get(f"/api/studies/{study_id}/report.pdf")
                self.assertEqual(pdf.status_code, 200, pdf.text[:200])
                self.assertTrue(pdf.content.startswith(b"%PDF"))

                with patch.object(app.genai, "generate", side_effect=RuntimeError):
                    failed_ai = client.post(
                        f"/api/studies/{study_id}/genai", data={"question": "test"}
                    )
                self.assertEqual(failed_ai.status_code, 503)

                decision = client.post(
                    f"/api/studies/{study_id}/decision",
                    data={"report": "reviewed", "status": "approved"},
                )
                self.assertEqual(decision.json()["status"], "approved")
                self.assertEqual(
                    client.post(
                        f"/api/studies/{study_id}/decision",
                        data={"report": "changed", "status": "approved"},
                    ).status_code,
                    409,
                )


if __name__ == "__main__":
    unittest.main()
