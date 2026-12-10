
import { useEffect, useState } from "react";
import { checkBackend } from "./services/api";

function App() {
  const [status, setStatus] = useState("Checking backend...");

  useEffect(() => {
    checkBackend()
      .then((data) => setStatus(data.status))
      .catch(() => setStatus("Backend connection failed"));
  }, []);

  return (
    <div>
      <h1>AI Software Engineering Platform</h1>
      <p>Backend Status: {status}</p>
    </div>
  );
}

export default App;
