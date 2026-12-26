
import { useEffect, useState, useRef, useCallback } from "react";
import {
  Routes,
  Route,
  Link,
  useNavigate
} from "react-router-dom";

import "./App.css";

const API_URL = "http://127.0.0.1:8000";
const WS_URL = "ws://127.0.0.1:8000/ws?matchId=demo";

// =====================================
// HELPERS
// =====================================

function getSavedUser() {
  try {
    const savedUser = sessionStorage.getItem("krikbuzz_user");
    return savedUser ? JSON.parse(savedUser) : null;
  } catch {
    return null;
  }
}

function getToken() {
  return sessionStorage.getItem("krikbuzz_token");
}

async function readResponse(response) {
  return response.json().catch(() => ({}));
}

function getMatchId(match) {
  return match?.id || match?.match_id || "demo";
}

// =====================================
// MAIN APP
// =====================================

function App() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route path="/leaderboard" element={<Leaderboard />} />
      <Route path="/chat" element={<ChatPage />} />
      <Route path="/ask" element={<AskMatch />} />
      <Route path="/admin" element={<AdminDashboard />} />
    </Routes>
  );
}

// =====================================
// DASHBOARD
// =====================================

function Dashboard() {
  const [match, setMatch] = useState(null);
  const [balls, setBalls] = useState([]);
  const [error, setError] = useState("");
  const [connection, setConnection] = useState("Connecting");

  const navigate = useNavigate();
  const user = getSavedUser();

  const handleLogout = () => {
    sessionStorage.removeItem("krikbuzz_token");
    sessionStorage.removeItem("krikbuzz_user");
    navigate("/");
    window.location.reload();
  };

  useEffect(() => {
    let socket = null;
    let reconnectTimer = null;
    let active = true;
    let lastSeq = 0;

    async function fetchInitialData() {
      try {
        const matchResponse = await fetch(
          `${API_URL}/api/matches/demo`
        );

        if (!matchResponse.ok) {
          throw new Error("Unable to load match.");
        }

        const matchData = await matchResponse.json();

        if (!active) return;

        setMatch(matchData);

        const ballResponse = await fetch(
          `${API_URL}/api/matches/demo/balls?since=0`
        );

        if (!ballResponse.ok) {
          throw new Error("Unable to load ball history.");
        }

        const result = await ballResponse.json();

        const ballData = Array.isArray(result)
          ? result
          : result.balls || [];

        const sortedBalls = [...ballData].sort(
          (a, b) =>
            Number(a.seq ?? a.ball_number ?? 0) -
            Number(b.seq ?? b.ball_number ?? 0)
        );

        if (!active) return;

        if (sortedBalls.length) {
          lastSeq = Math.max(
            ...sortedBalls.map(ball =>
              Number(ball.seq ?? ball.ball_number ?? 0)
            )
          );
        }

        setBalls(sortedBalls.slice(-20).reverse());
        setError("");

      } catch (err) {
        if (active) setError(err.message);
        console.error("Initial data error:", err);
      }
    }

    function handleBallUpdate(data) {
      const newBall = data.ball || data;
      const seq = Number(
        data.seq ??
        newBall.seq ??
        newBall.ball_number ??
        0
      );

      if (seq && seq <= lastSeq) return;

      if (seq) lastSeq = seq;

      setMatch(previous => {
        if (!previous) return previous;

        return {
          ...previous,
          score: data.score ?? previous.score,
          overs: data.overs ?? previous.overs,
          run_rate: data.run_rate ?? previous.run_rate,
          status: data.status ?? previous.status
        };
      });

      setBalls(previous => {
        const exists = previous.some(
          ball =>
            Number(ball.seq ?? ball.ball_number ?? 0) === seq
        );

        if (exists) return previous;

        return [newBall, ...previous].slice(0, 20);
      });
    }

    function connectWebSocket() {
      if (!active) return;

      setConnection("Connecting");

      socket = new WebSocket(
        `${WS_URL}&since=${lastSeq}`
      );

      socket.onopen = () => {
        if (active) {
          setConnection("Connected");
          setError("");
        }
      };

      socket.onmessage = event => {
        try {
          const data = JSON.parse(event.data);

          if (
            data.type === "ball" ||
            data.type === "ball_update"
          ) {
            handleBallUpdate(data);
          }

          if (data.type === "match_completed") {
            setMatch(previous =>
              previous
                ? { ...previous, status: "COMPLETED" }
                : previous
            );
            setConnection("Match Completed");
          }

        } catch (err) {
          console.error("WebSocket message error:", err);
        }
      };

      socket.onclose = () => {
        if (active) {
          setConnection("Disconnected");
          reconnectTimer = setTimeout(connectWebSocket, 3000);
        }
      };

      socket.onerror = err => {
        console.error("WebSocket error:", err);
        if (active) setConnection("Disconnected");
      };
    }

    async function start() {
      await fetchInitialData();

      if (active) connectWebSocket();
    }

    start();

    return () => {
      active = false;
      clearTimeout(reconnectTimer);

      if (socket) socket.close();
    };
  }, []);

  if (error && !match) {
    return (
      <div className="app">
        <h2 className="message">{error}</h2>
        <button
          className="prediction-submit"
          onClick={() => window.location.reload()}
        >
          Retry
        </button>
      </div>
    );
  }

  if (!match) {
    return <h2 className="message">Loading Match...</h2>;
  }

  return (
    <div className="app">
      <nav className="navbar">
        <h1>KRIKBUZZ <span>LIVE</span></h1>

        <div className="nav-links">
          <Link to="/">Home</Link>
          <a href="#matches">Matches</a>
          <a href="#predictions">Predictions</a>
          <Link to="/leaderboard">Leaderboard</Link>
          <Link to="/chat">Fan Chat</Link>
          <Link to="/ask">Ask the Match</Link>

          {String(user?.role || "").toLowerCase() === "admin" && (
            <Link to="/admin">Admin Panel</Link>
          )}
        </div>

        <div className="user-menu">
          {user ? (
            <>
              <span>Welcome, {user.name}</span>
              <button className="login-btn" onClick={handleLogout}>
                Logout
              </button>
            </>
          ) : (
            <>
              <button
                className="login-btn"
                onClick={() => navigate("/login")}
              >
                Login
              </button>
              <button
                className="login-btn"
                onClick={() => navigate("/signup")}
              >
                Sign Up
              </button>
            </>
          )}
        </div>
      </nav>

      <main className="container">
        <div className="live-label">
          ● {match.status} MATCH
        </div>

        <h2>{match.team1} vs {match.team2}</h2>

        <p className="subtitle">
          T20 International · Demo Match
        </p>

        <p className="connection-status">
          WebSocket: {connection}
        </p>

        {error && (
          <p className="prediction-message">{error}</p>
        )}

        <section className="score-card" id="matches">
          <div className="team">
            <h3>IND</h3>
            <p>{match.team1}</p>
          </div>

          <div className="score">
            <h1>{match.score}</h1>
            <p>{match.overs} Overs</p>
            <span>Run Rate: {match.run_rate}</span>
          </div>

          <div className="team">
            <h3>AUS</h3>
            <p>{match.team2}</p>
          </div>
        </section>

        <section className="info-grid">
          <div className="info-card">
            <h3>Current Status</h3>
            <p>
              {match.status === "COMPLETED"
                ? "Match Completed"
                : "Match Live"}
            </p>
          </div>

          <div className="info-card">
            <h3>Match ID</h3>
            <p>{getMatchId(match)}</p>
          </div>

          <div className="info-card">
            <h3>Match Type</h3>
            <p>T20</p>
          </div>
        </section>

        <PredictionSection
          match={match}
          user={user}
          balls={balls}
          onLogin={() => navigate("/login")}
        />

        <h2 className="section-title">Live Commentary</h2>

        <section className="commentary">
          {balls.length === 0 ? (
            <p>Waiting for ball updates...</p>
          ) : (
            balls.map((ball, index) => (
              <div
                className="ball-item"
                key={`${ball.seq ?? ball.ball_number}-${index}`}
              >
                <div className="ball-number">
                  {ball.ball_number ?? ball.seq}
                </div>

                <div className="ball-details">
                  <h3>{ball.commentary || "Ball update"}</h3>

                  <p>
                    Runs: {ball.runs ?? 0}
                    {ball.wicket ? " · WICKET" : ""}
                  </p>

                  <small>
                    {ball.created_at
                      ? new Date(ball.created_at).toLocaleTimeString()
                      : ""}
                  </small>
                </div>
              </div>
            ))
          )}
        </section>
      </main>
    </div>
  );
}

// =====================================
// ASK THE MATCH
// =====================================

function AskMatch() {
  const navigate = useNavigate();

  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([
    {
      type: "bot",
      text: "Hello! Ask me about the current score, overs, run rate or match status."
    }
  ]);

  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: "smooth"
    });
  }, [messages]);

  async function handleAsk(event) {
    event.preventDefault();

    const cleanQuestion = question.trim();

    if (!cleanQuestion || loading) return;

    setMessages(previous => [
      ...previous,
      { type: "user", text: cleanQuestion }
    ]);

    setQuestion("");
    setLoading(true);

    try {
      const response = await fetch(`${API_URL}/api/ask/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          match_id: "demo",
          question: cleanQuestion
        })
      });

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "Unable to get answer.");
      }

      setMessages(previous => [
        ...previous,
        {
          type: "bot",
          text: data.answer || "No answer received."
        }
      ]);

    } catch (err) {
      setMessages(previous => [
        ...previous,
        { type: "bot", text: `Error: ${err.message}` }
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app">
      <nav className="navbar">
        <h1>KRIKBUZZ <span>LIVE</span></h1>
        <div className="nav-links">
          <Link to="/">Home</Link>
          <Link to="/leaderboard">Leaderboard</Link>
          <Link to="/chat">Fan Chat</Link>
          <Link to="/ask">Ask the Match</Link>
        </div>
      </nav>

      <main className="container">
        <h2 className="section-title">Ask the Match</h2>
        <p className="subtitle">
          Ask questions about the live cricket match.
        </p>

        <section className="commentary">
          <h3>🤖 Match Assistant</h3>

          <div
            style={{
              minHeight: "300px",
              maxHeight: "450px",
              overflowY: "auto",
              padding: "15px"
            }}
          >
            {messages.map((item, index) => (
              <div
                key={index}
                style={{
                  display: "flex",
                  justifyContent:
                    item.type === "user" ? "flex-end" : "flex-start",
                  marginBottom: "15px"
                }}
              >
                <div
                  style={{
                    maxWidth: "80%",
                    padding: "12px 16px",
                    borderRadius: "12px",
                    background:
                      item.type === "user" ? "#1457d9" : "#18263a",
                    color: "white"
                  }}
                >
                  <strong>
                    {item.type === "user" ? "You" : "Match Assistant"}
                  </strong>
                  <p style={{ marginTop: "6px" }}>{item.text}</p>
                </div>
              </div>
            ))}

            {loading && <p>Assistant is thinking...</p>}
            <div ref={messagesEndRef} />
          </div>

          <form
            onSubmit={handleAsk}
            style={{
              display: "flex",
              gap: "10px",
              flexWrap: "wrap",
              marginTop: "15px"
            }}
          >
            <input
              type="text"
              placeholder="Ask about score, overs, run rate..."
              value={question}
              onChange={event => setQuestion(event.target.value)}
              maxLength={300}
              required
              style={{ flex: "1", minWidth: "180px" }}
            />

            <button
              type="submit"
              className="prediction-submit"
              disabled={loading || !question.trim()}
            >
              {loading ? "Asking..." : "Ask"}
            </button>
          </form>
        </section>

        <button
          className="prediction-submit"
          onClick={() => navigate("/")}
        >
          Back to Home
        </button>
      </main>
    </div>
  );
}

// =====================================
// FAN CHAT
// =====================================

function ChatPage() {
  const navigate = useNavigate();

  const [messages, setMessages] = useState([]);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [connection, setConnection] = useState("Connecting");

  const messagesEndRef = useRef(null);
  const token = getToken();
  const user = getSavedUser();

  useEffect(() => {
    let socket;
    let reconnectTimer;
    let active = true;

    async function loadMessages() {
      try {
        const response = await fetch(
          `${API_URL}/api/chat/?match_id=demo`
        );

        if (!response.ok) {
          throw new Error("Unable to load chat messages.");
        }

        const data = await response.json();

        if (active) {
          setMessages(
            Array.isArray(data)
              ? data
              : Array.isArray(data.messages)
              ? data.messages
              : []
          );
        }
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    }

    function connectSocket() {
      if (!active) return;

      socket = new WebSocket(WS_URL);

      socket.onopen = () => {
        if (active) setConnection("Connected");
      };

      socket.onmessage = event => {
        try {
          const data = JSON.parse(event.data);

          if (data.type === "chat_message" && data.message) {
            const incoming = data.message;

            setMessages(previous => {
              const exists = previous.some(
                item =>
                  item.user_id === incoming.user_id &&
                  item.created_at === incoming.created_at
              );

              return exists
                ? previous
                : [...previous, incoming].slice(-50);
            });
          }
        } catch (err) {
          console.error("Chat WebSocket error:", err);
        }
      };

      socket.onclose = () => {
        if (active) {
          setConnection("Disconnected");
          reconnectTimer = setTimeout(connectSocket, 3000);
        }
      };

      socket.onerror = () => {
        if (active) setConnection("Disconnected");
      };
    }

    loadMessages();
    connectSocket();

    return () => {
      active = false;
      clearTimeout(reconnectTimer);
      if (socket) socket.close();
    };
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: "smooth"
    });
  }, [messages]);

  async function sendMessage(event) {
    event.preventDefault();

    if (sending) return;

    if (!user || !token) {
      setError("Please login to send messages.");
      return;
    }

    const cleanMessage = message.trim();
    if (!cleanMessage) return;

    setSending(true);
    setError("");

    const controller = new AbortController();
    const timeoutId = setTimeout(
      () => controller.abort(),
      45000
    );

    try {
      const response = await fetch(`${API_URL}/api/chat/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          match_id: "demo",
          message: cleanMessage
        }),
        signal: controller.signal
      });

      const data = await readResponse(response);

      if (!response.ok) {
        let detail = data.detail || "Message could not be sent.";

        if (response.status === 503) {
          detail = "AI moderation is temporarily unavailable. Please try again later.";
        } else if (response.status === 401) {
          detail = "Your login session has expired. Please login again.";
        } else if (response.status === 429) {
          detail = "You are sending messages too quickly. Please wait.";
        }

        throw new Error(detail);
      }

      setMessage("");

      if (data.chat) {
        setMessages(previous => {
          const incoming = data.chat;

          const exists = previous.some(
            item =>
              item.user_id === incoming.user_id &&
              item.created_at === incoming.created_at
          );

          return exists
            ? previous
            : [...previous, incoming].slice(-50);
        });
      }

    } catch (err) {
      setError(
        err.name === "AbortError"
          ? "Request timed out. Refresh chat before retrying."
          : err.message
      );
    } finally {
      clearTimeout(timeoutId);
      setSending(false);
    }
  }

  return (
    <div className="app">
      <nav className="navbar">
        <h1>KRIKBUZZ <span>LIVE</span></h1>

        <div className="nav-links">
          <Link to="/">Home</Link>
          <Link to="/leaderboard">Leaderboard</Link>
          <Link to="/chat">Fan Chat</Link>
          <Link to="/ask">Ask the Match</Link>

          {String(user?.role || "").toLowerCase() === "admin" && (
            <Link to="/admin">Admin Panel</Link>
          )}
        </div>

        <div className="user-menu">
          {user ? (
            <span>Welcome, {user.name}</span>
          ) : (
            <button
              className="login-btn"
              onClick={() => navigate("/login")}
            >
              Login
            </button>
          )}
        </div>
      </nav>

      <main className="container">
        <h2 className="section-title">Fan Chat</h2>
        <p className="subtitle">Talk cricket with other fans!</p>

        <p className="connection-status">
          Chat Connection: {connection}
        </p>

        <section className="commentary">
          <h3>Live Chat</h3>

          <div
            className="chat-messages"
            style={{
              maxHeight: "420px",
              minHeight: "280px",
              overflowY: "auto",
              padding: "12px"
            }}
          >
            {loading ? (
              <p>Loading messages...</p>
            ) : messages.length === 0 ? (
              <p>No messages yet. Start the conversation!</p>
            ) : (
              messages.map((item, index) => (
                <div
                  className="ball-item"
                  key={`${item.created_at}-${index}`}
                  style={{ marginBottom: "10px" }}
                >
                  <div className="ball-details">
                    <h3>{item.user_name}</h3>
                    <p>{item.message}</p>
                    <small>
                      {item.created_at
                        ? new Date(item.created_at).toLocaleTimeString()
                        : ""}
                    </small>
                  </div>
                </div>
              ))
            )}

            <div ref={messagesEndRef} />
          </div>

          {error && (
            <p className="prediction-message" role="alert">
              {error}
            </p>
          )}

          {user ? (
            <form
              onSubmit={sendMessage}
              style={{
                display: "flex",
                gap: "10px",
                marginTop: "15px",
                flexWrap: "wrap"
              }}
            >
              <input
                type="text"
                placeholder="Write your message..."
                value={message}
                onChange={event => setMessage(event.target.value)}
                maxLength={500}
                required
                style={{ flex: "1", minWidth: "180px" }}
              />

              <button
                type="submit"
                className="prediction-submit"
                disabled={sending || !message.trim()}
              >
                {sending ? "Sending..." : "Send"}
              </button>
            </form>
          ) : (
            <div className="prediction-login">
              <p>Login to join the Fan Chat.</p>
              <button onClick={() => navigate("/login")}>
                Login Now
              </button>
            </div>
          )}
        </section>

        <button
          className="prediction-submit"
          onClick={() => navigate("/")}
        >
          Back to Home
        </button>
      </main>
    </div>
  );
}

// =====================================
// LEADERBOARD
// =====================================

function Leaderboard() {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const navigate = useNavigate();
  const user = getSavedUser();

  useEffect(() => {
    let active = true;

    async function fetchLeaderboard() {
      try {
        const response = await fetch(
          `${API_URL}/api/leaderboard/`
        );

        const data = await readResponse(response);

        if (!response.ok) {
          throw new Error(
            data.detail || "Unable to load leaderboard."
          );
        }

        if (active) {
          setUsers(data.leaderboard || []);
        }
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    }

    fetchLeaderboard();

    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="app">
      <nav className="navbar">
        <h1>KRIKBUZZ <span>LIVE</span></h1>

        <div className="nav-links">
          <Link to="/">Home</Link>
          <Link to="/leaderboard">Leaderboard</Link>
          <Link to="/chat">Fan Chat</Link>
          <Link to="/ask">Ask the Match</Link>

          {String(user?.role || "").toLowerCase() === "admin" && (
            <Link to="/admin">Admin Panel</Link>
          )}
        </div>

        <div className="user-menu">
          {user ? (
            <span>Welcome, {user.name}</span>
          ) : (
            <button
              className="login-btn"
              onClick={() => navigate("/login")}
            >
              Login
            </button>
          )}
        </div>
      </nav>

      <main className="container">
        <h2 className="section-title">🏆 Leaderboard</h2>
        <p className="subtitle">
          Top players ranked by prediction points
        </p>

        {loading ? (
          <p className="message">Loading leaderboard...</p>
        ) : error ? (
          <p className="message">{error}</p>
        ) : users.length === 0 ? (
          <p className="message">
            No leaderboard data available yet.
          </p>
        ) : (
          <section className="commentary">
            {users.map(player => (
              <div className="ball-item" key={player.user_id}>
                <div className="ball-number">
                  {player.rank === 1
                    ? "🥇"
                    : player.rank === 2
                    ? "🥈"
                    : player.rank === 3
                    ? "🥉"
                    : `#${player.rank}`}
                </div>

                <div className="ball-details">
                  <h3>{player.user_name}</h3>
                  <p>
                    Total Predictions: {player.total_predictions}
                  </p>
                  <small>{player.total_points} Points</small>
                </div>

                <strong>{player.total_points} pts</strong>
              </div>
            ))}
          </section>
        )}

        <button
          className="prediction-submit"
          onClick={() => navigate("/")}
        >
          Back to Home
        </button>
      </main>
    </div>
  );
}

// =====================================
// WINNER + OVER PREDICTION SECTION
// =====================================

function PredictionSection({ match, user, balls, onLogin }) {
  const token = getToken();
  const matchId = getMatchId(match);

  // Winner prediction
  const [selectedTeam, setSelectedTeam] = useState("");
  const [winnerMessage, setWinnerMessage] = useState("");
  const [winnerLoading, setWinnerLoading] = useState(false);
  const [myPredictions, setMyPredictions] = useState([]);

  // Over prediction
  const [predictionWindow, setPredictionWindow] = useState(null);
  const [selectedBucket, setSelectedBucket] = useState("");
  const [overPredictions, setOverPredictions] = useState([]);
  const [overMessage, setOverMessage] = useState("");
  const [overLoading, setOverLoading] = useState(false);
  const [windowLoading, setWindowLoading] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(false);

  const fetchMyPredictions = useCallback(async () => {
    if (!token) {
      setMyPredictions([]);
      return;
    }

    try {
      const response = await fetch(
        `${API_URL}/api/predictions/me`,
        {
          headers: {
            Authorization: `Bearer ${token}`
          }
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "Unable to load predictions.");
      }

      setMyPredictions(
        Array.isArray(data)
          ? data
          : Array.isArray(data.predictions)
          ? data.predictions
          : []
      );
    } catch (err) {
      console.error("Winner prediction history:", err);
    }
  }, [token]);

  // =====================================
  // FETCH PREDICTION WINDOW
  // =====================================

  const fetchPredictionWindow = useCallback(async () => {
    try {
      const currentToken = getToken();

      const windowResponse = await fetch(
        `${API_URL}/api/matches/${encodeURIComponent(matchId)}/prediction-window`,
        {
          headers: currentToken
            ? {
                Authorization: `Bearer ${currentToken}`
              }
            : {}
        }
      );

      const data = await readResponse(windowResponse);

      if (!windowResponse.ok) {
        throw new Error(
          data.detail || "Unable to load prediction window."
        );
      }

      setPredictionWindow(
        data.prediction_window ||
        data.window ||
        data
      );

    } catch (err) {
      console.error("Prediction window:", err);
      setPredictionWindow(null);

    } finally {
      setWindowLoading(false);
    }
  }, [matchId]);

  // =====================================
  // FETCH OVER PREDICTION HISTORY
  // =====================================

  const fetchOverPredictions = useCallback(async () => {
    if (!token) {
      setOverPredictions([]);
      return;
    }

    setHistoryLoading(true);

    try {
      const response = await fetch(
        `${API_URL}/api/matches/${encodeURIComponent(matchId)}/predictions/me`,
        {
          headers: {
            Authorization: `Bearer ${token}`
          }
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(
          data.detail || "Unable to load over predictions."
        );
      }

      setOverPredictions(
        Array.isArray(data)
          ? data
          : Array.isArray(data.predictions)
          ? data.predictions
          : []
      );

    } catch (err) {
      console.error("Over prediction history:", err);

    } finally {
      setHistoryLoading(false);
    }
  }, [matchId, token]);

  useEffect(() => {
    fetchMyPredictions();
    fetchOverPredictions();
    fetchPredictionWindow();

    const interval = setInterval(() => {
      fetchPredictionWindow();
    }, 4000);

    return () => clearInterval(interval);
  }, [
    fetchMyPredictions,
    fetchOverPredictions,
    fetchPredictionWindow
  ]);

  // Refresh prediction window when a new ball arrives.
  useEffect(() => {
    fetchPredictionWindow();
  }, [
    balls?.[0]?.seq,
    balls?.[0]?.ball_number,
    fetchPredictionWindow
  ]);

  const currentPrediction = myPredictions.find(
    item => String(item.match_id) === String(matchId)
  );

  // =====================================
  // WINNER PREDICTION SUBMIT
  // =====================================

  async function handleWinnerPrediction() {
    if (!user || !token) {
      onLogin();
      return;
    }

    if (!selectedTeam) {
      setWinnerMessage("Please select a team.");
      return;
    }

    setWinnerLoading(true);
    setWinnerMessage("");

    try {
      const response = await fetch(
        `${API_URL}/api/predictions/`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
          },
          body: JSON.stringify({
            match_id: matchId,
            predicted_winner: selectedTeam
          })
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(
          data.detail || "Winner prediction failed."
        );
      }

      setWinnerMessage(
        data.message || "Winner prediction submitted!"
      );

      setSelectedTeam("");
      await fetchMyPredictions();

    } catch (err) {
      setWinnerMessage(err.message);

    } finally {
      setWinnerLoading(false);
    }
  }

  // =====================================
  // PREDICTION WINDOW VALUES
  // =====================================

  const windowInnings = Number(
    predictionWindow?.innings ??
    predictionWindow?.current_innings ??
    0
  );

  const windowOver = Number(
    predictionWindow?.over ??
    predictionWindow?.next_over ??
    0
  );

  const windowOpen = Boolean(
    predictionWindow?.can_predict ??
    predictionWindow?.is_open ??
    predictionWindow?.prediction_open ??
    predictionWindow?.open ??
    false
  );

  const alreadyPredicted = overPredictions.some(
    item =>
      Number(item.innings) === windowInnings &&
      Number(item.over) === windowOver &&
      String(item.match_id) === String(matchId)
  );

  // =====================================
  // OVER PREDICTION SUBMIT
  // =====================================

  async function handleOverPrediction() {
    if (!user || !token) {
      onLogin();
      return;
    }

    if (!selectedBucket) {
      setOverMessage("Please select a runs range.");
      return;
    }

    if (
      !windowInnings ||
      !windowOver ||
      !windowOpen ||
      match.status !== "LIVE"
    ) {
      setOverMessage("This prediction window is closed.");
      await fetchPredictionWindow();
      return;
    }

    setOverLoading(true);
    setOverMessage("");

    try {
      // Recheck the latest window before submitting.
      // Authorization token is included in this request.

      const windowResponse = await fetch(
        `${API_URL}/api/matches/${encodeURIComponent(matchId)}/prediction-window`,
        {
          headers: {
            Authorization: `Bearer ${token}`
          }
        }
      );

      const latestData = await readResponse(windowResponse);

      if (!windowResponse.ok) {
        throw new Error(
          latestData.detail || "Unable to verify prediction window."
        );
      }

      const latestWindow =
        latestData.prediction_window ||
        latestData.window ||
        latestData;

      const latestInnings = Number(
        latestWindow.innings ??
        latestWindow.current_innings ??
        0
      );

      const latestOver = Number(
        latestWindow.over ??
        latestWindow.next_over ??
        0
      );

      const latestOpen = Boolean(
        latestWindow.can_predict ??
        latestWindow.is_open ??
        latestWindow.prediction_open ??
        latestWindow.open ??
        false
      );

      if (
        !latestOpen ||
        latestInnings !== windowInnings ||
        latestOver !== windowOver
      ) {
        setPredictionWindow(latestWindow);

        throw new Error(
          latestWindow.message ||
          "This over has started or the prediction window has closed."
        );
      }

      // Submit prediction.
      const response = await fetch(
        `${API_URL}/api/matches/${encodeURIComponent(matchId)}/predictions`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
          },
          body: JSON.stringify({
            innings: windowInnings,
            over: windowOver,
            bucket: selectedBucket
          })
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(
          data.detail || "Over prediction failed."
        );
      }

      setOverMessage(
        data.message || "Over prediction submitted successfully!"
      );

      setSelectedBucket("");

      await Promise.all([
        fetchOverPredictions(),
        fetchPredictionWindow()
      ]);

    } catch (err) {
      setOverMessage(err.message);
      await fetchPredictionWindow();

    } finally {
      setOverLoading(false);
    }
  }

  const totalOverPoints = overPredictions.reduce(
    (total, item) =>
      total + (item.scored ? Number(item.points || 0) : 0),
    0
  );

  return (
    <section className="prediction-section" id="predictions">

      {/* WINNER PREDICTION */}

      <h2>🏆 Match Winner Prediction</h2>

      <p>
        Choose which team you think will win this match.
      </p>

      {!user ? (
        <div className="prediction-login">
          <p>Login to submit your prediction.</p>
          <button onClick={onLogin}>Login Now</button>
        </div>
      ) : currentPrediction ? (
        <div className="prediction-success">
          <h3>Prediction Submitted!</h3>
          <p>
            Your prediction:{" "}
            <strong>{currentPrediction.predicted_winner}</strong>
          </p>
          <p>
            Result: {currentPrediction.result_status || "PENDING"}
          </p>
          <p>Points: {currentPrediction.points ?? 0}</p>
        </div>
      ) : match.status !== "LIVE" ? (
        <p>Winner predictions are closed.</p>
      ) : (
        <>
          <div className="prediction-teams">
            <button
              type="button"
              className={selectedTeam === match.team1 ? "selected" : ""}
              onClick={() => setSelectedTeam(match.team1)}
            >
              {match.team1}
            </button>

            <button
              type="button"
              className={selectedTeam === match.team2 ? "selected" : ""}
              onClick={() => setSelectedTeam(match.team2)}
            >
              {match.team2}
            </button>
          </div>

          <button
            className="prediction-submit"
            onClick={handleWinnerPrediction}
            disabled={winnerLoading || !selectedTeam}
          >
            {winnerLoading ? "Submitting..." : "Submit Winner Prediction"}
          </button>
        </>
      )}

      {winnerMessage && (
        <p className="prediction-message" role="status">
          {winnerMessage}
        </p>
      )}

      <div className="my-predictions">
        <h3>My Winner Predictions</h3>

        {!user ? (
          <p>Login to see your predictions.</p>
        ) : myPredictions.length === 0 ? (
          <p>No winner predictions submitted yet.</p>
        ) : (
          myPredictions.map((item, index) => (
            <div
              className="prediction-history-item"
              key={item.prediction_id || `${item.match_id}-${index}`}
            >
              <p>Match: {item.match_id}</p>
              <p>Winner: {item.predicted_winner}</p>
              <p>Result: {item.result_status || "PENDING"}</p>
              <p>Points: {item.points ?? 0}</p>
            </div>
          ))
        )}
      </div>

      <hr />

      {/* OVER PREDICTION */}

      <h2>🎯 Over Runs Prediction</h2>

      <p>
        Predict the total team runs in the upcoming over.
        Points are awarded according to the backend scoring rules.
      </p>

      <div className="info-grid">
        <div className="info-card">
          <h3>Total Over Points</h3>
          <p>{totalOverPoints}</p>
        </div>

        <div className="info-card">
          <h3>Over Predictions</h3>
          <p>{overPredictions.length}</p>
        </div>
      </div>

      {!user ? (
        <div className="prediction-login">
          <p>Login to participate in over predictions.</p>
          <button onClick={onLogin}>Login Now</button>
        </div>
      ) : windowLoading ? (
        <p>Loading prediction window...</p>
      ) : match.status !== "LIVE" ? (
        <p>Over predictions are unavailable because the match is not live.</p>
      ) : !windowOpen || !windowInnings || !windowOver ? (
        <p>
          {predictionWindow?.message ||
            "No prediction window is currently available."}
        </p>
      ) : alreadyPredicted ? (
        <div className="prediction-success">
          <h3>Prediction Submitted!</h3>
          <p>
            Innings {windowInnings} · Over {windowOver}
          </p>
          <p>You have already submitted a prediction for this over.</p>
        </div>
      ) : (
        <div className="over-prediction-box">
          <h3>
            Innings {windowInnings} · Over {windowOver}
          </h3>

          <p>Select the expected total runs:</p>

          <div className="prediction-teams">
            {["0-5", "6-10", "11+"].map(bucket => (
              <button
                key={bucket}
                type="button"
                className={
                  selectedBucket === bucket ? "selected" : ""
                }
                onClick={() => {
                  setSelectedBucket(bucket);
                  setOverMessage("");
                }}
              >
                {bucket} Runs
              </button>
            ))}
          </div>

          <button
            className="prediction-submit"
            onClick={handleOverPrediction}
            disabled={overLoading || !selectedBucket}
          >
            {overLoading ? "Submitting..." : "Submit Over Prediction"}
          </button>

          <p className="connection-status">
            The server checks whether this over is still open.
          </p>
        </div>
      )}

      {overMessage && (
        <p className="prediction-message" role="status">
          {overMessage}
        </p>
      )}

      {/* OVER PREDICTION HISTORY */}

      <div className="my-predictions">
        <h3>My Over Prediction History</h3>

        {!user ? (
          <p>Login to see your over prediction history.</p>
        ) : historyLoading ? (
          <p>Loading prediction history...</p>
        ) : overPredictions.length === 0 ? (
          <p>No over predictions submitted yet.</p>
        ) : (
          [...overPredictions]
            .sort((a, b) =>
              Number(b.innings) - Number(a.innings) ||
              Number(b.over) - Number(a.over)
            )
            .map((item, index) => (
              <div
                className="prediction-history-item"
                key={`${item.innings}-${item.over}-${index}`}
              >
                <h4>
                  Innings {item.innings} · Over {item.over}
                </h4>

                <p>Your Prediction: {item.bucket}</p>
                <p>Actual Runs: {item.actual_runs ?? "Pending"}</p>
                <p>Actual Range: {item.actual_bucket || "Pending"}</p>
                <p>Status: {item.scored ? "Scored" : "Pending"}</p>
                <strong>Points: {item.points ?? 0}</strong>
              </div>
            ))
        )}
      </div>
    </section>
  );
}

// =====================================
// SIGNUP
// =====================================

function Signup() {
  const navigate = useNavigate();

  const [form, setForm] = useState({
    name: "",
    email: "",
    password: ""
  });

  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  function handleChange(event) {
    setForm(previous => ({
      ...previous,
      [event.target.name]: event.target.value
    }));
  }

  async function handleSignup(event) {
    event.preventDefault();
    setMessage("");
    setLoading(true);

    try {
      const response = await fetch(
        `${API_URL}/api/auth/signup`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify(form)
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "Signup failed.");
      }

      setMessage("Signup successful! Please login.");
      setTimeout(() => navigate("/login"), 1200);

    } catch (err) {
      setMessage(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <h1>KRIKBUZZ <span>LIVE</span></h1>
        <h2>Create Account</h2>
        <p>Join the Krikbuzz Live community</p>

        <form onSubmit={handleSignup}>
          <input
            type="text"
            name="name"
            placeholder="Full Name"
            value={form.name}
            onChange={handleChange}
            required
          />

          <input
            type="email"
            name="email"
            placeholder="Email Address"
            value={form.email}
            onChange={handleChange}
            required
          />

          <input
            type="password"
            name="password"
            placeholder="Password (minimum 8 characters)"
            value={form.password}
            onChange={handleChange}
            minLength={8}
            required
          />

          <button type="submit" disabled={loading}>
            {loading ? "Creating Account..." : "Sign Up"}
          </button>
        </form>

        {message && <p className="auth-message">{message}</p>}

        <p>
          Already have an account? <Link to="/login">Login</Link>
        </p>

        <Link to="/">Back to Home</Link>
      </div>
    </div>
  );
}

// =====================================
// LOGIN
// =====================================

function Login() {
  const navigate = useNavigate();

  const [form, setForm] = useState({
    email: "",
    password: ""
  });

  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  function handleChange(event) {
    setForm(previous => ({
      ...previous,
      [event.target.name]: event.target.value
    }));
  }

  async function handleLogin(event) {
    event.preventDefault();
    setMessage("");
    setLoading(true);

    try {
      const response = await fetch(
        `${API_URL}/api/auth/login`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify(form)
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "Login failed.");
      }

      const token = data.token || data.access_token;

      if (!token) {
        throw new Error("Authentication token was not returned.");
      }

      const loggedInUser = {
        ...(data.user || {}),
        name: data.user?.name || data.name || "",
        email: data.user?.email || data.email || form.email,
        role: data.user?.role || data.role || "user"
      };

      sessionStorage.setItem("krikbuzz_token", token);
      sessionStorage.setItem(
        "krikbuzz_user",
        JSON.stringify(loggedInUser)
      );

      setMessage("Login successful!");

      setTimeout(() => {
        navigate(
          String(loggedInUser.role).toLowerCase() === "admin"
            ? "/admin"
            : "/"
        );
      }, 800);

    } catch (err) {
      setMessage(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <h1>KRIKBUZZ <span>LIVE</span></h1>
        <h2>Welcome Back!</h2>
        <p>Login to your account</p>

        <form onSubmit={handleLogin}>
          <input
            type="email"
            name="email"
            placeholder="Email Address"
            value={form.email}
            onChange={handleChange}
            required
          />

          <input
            type="password"
            name="password"
            placeholder="Password"
            value={form.password}
            onChange={handleChange}
            required
          />

          <button type="submit" disabled={loading}>
            {loading ? "Logging In..." : "Login"}
          </button>
        </form>

        {message && <p className="auth-message">{message}</p>}

        <p>
          Don't have an account? <Link to="/signup">Sign Up</Link>
        </p>

        <Link to="/">Back to Home</Link>
      </div>
    </div>
  );
}

// =====================================
// ADMIN DASHBOARD
// =====================================

function AdminDashboard() {
  const navigate = useNavigate();
  const token = getToken();

  const [dashboard, setDashboard] = useState(null);
  const [users, setUsers] = useState([]);
  const [matches, setMatches] = useState([]);
  const [predictions, setPredictions] = useState([]);
  const [overPredictions, setOverPredictions] = useState([]);
  const [chatMessages, setChatMessages] = useState([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [searchUser, setSearchUser] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");

  const [matchForm, setMatchForm] = useState({
    match_id: "",
    team1: "",
    team2: "",
    venue: "",
    status: "UPCOMING",
    start_time: ""
  });

  const [editingMatchId, setEditingMatchId] = useState("");
  const [matchActionMessage, setMatchActionMessage] = useState("");
  const [matchActionError, setMatchActionError] = useState("");
  const [savingMatch, setSavingMatch] = useState(false);

  const getAdminHeaders = () => ({
    Authorization: `Bearer ${token}`
  });

  const getMatchIdFromItem = item =>
    item?.id || item?.match_id || "";

  const loadAdminData = useCallback(async () => {
    if (!token) {
      setError("Please login with your Admin account.");
      setLoading(false);
      return;
    }

    setLoading(true);

    try {
      const headers = getAdminHeaders();

      const dashboardRes = await fetch(
        `${API_URL}/api/admin/dashboard`,
        { headers }
      );

      if (
        dashboardRes.status === 401 ||
        dashboardRes.status === 403
      ) {
        throw new Error(
          "Admin access denied. Please login with an Admin account."
        );
      }

      const dashboardData = await readResponse(dashboardRes);

      if (!dashboardRes.ok) {
        throw new Error(
          dashboardData.detail || "Unable to load Admin Dashboard."
        );
      }

      const endpoints = [
        "/api/admin/users",
        "/api/admin/matches",
        "/api/admin/predictions",
        "/api/admin/over-predictions",
        "/api/admin/chat"
      ];

      const responses = await Promise.all(
        endpoints.map(endpoint =>
          fetch(`${API_URL}${endpoint}`, { headers })
        )
      );

      if (responses.some(
        response =>
          response.status === 401 ||
          response.status === 403
      )) {
        throw new Error("Admin access denied.");
      }

      if (responses.some(response => !response.ok)) {
        throw new Error("Unable to load Admin Management data.");
      }

      const [
        usersData,
        matchesData,
        predictionsData,
        overData,
        chatData
      ] = await Promise.all(
        responses.map(response => response.json())
      );

      setDashboard(dashboardData);
      setUsers(usersData.users || []);
      setMatches(matchesData.matches || []);
      setPredictions(predictionsData.predictions || []);
      setOverPredictions(overData.predictions || []);
      setChatMessages(chatData.messages || []);
      setError("");

    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadAdminData();
  }, [loadAdminData]);

  function handleLogout() {
    sessionStorage.removeItem("krikbuzz_token");
    sessionStorage.removeItem("krikbuzz_user");
    navigate("/login");
  }

  function resetMatchForm() {
    setMatchForm({
      match_id: "",
      team1: "",
      team2: "",
      venue: "",
      status: "UPCOMING",
      start_time: ""
    });

    setEditingMatchId("");
  }

  function editMatch(item) {
    const id = getMatchIdFromItem(item);

    setEditingMatchId(id);

    setMatchForm({
      match_id: id,
      team1: item.team1 || "",
      team2: item.team2 || "",
      venue: item.venue || "",
      status: item.status || "UPCOMING",
      start_time: item.start_time || ""
    });

    setMatchActionMessage("");
    setMatchActionError("");

    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function saveMatch(event) {
    event.preventDefault();

    setMatchActionMessage("");
    setMatchActionError("");

    const cleanId = matchForm.match_id.trim();
    const cleanTeam1 = matchForm.team1.trim();
    const cleanTeam2 = matchForm.team2.trim();

    if (!cleanId || !cleanTeam1 || !cleanTeam2) {
      setMatchActionError(
        "Match ID, Team 1 and Team 2 are required."
      );
      return;
    }

    if (cleanTeam1.toLowerCase() === cleanTeam2.toLowerCase()) {
      setMatchActionError("Please enter two different teams.");
      return;
    }

    const payload = {
      match_id: cleanId,
      team1: cleanTeam1,
      team2: cleanTeam2,
      venue: matchForm.venue.trim(),
      status: matchForm.status,
      start_time: matchForm.start_time
    };

    setSavingMatch(true);

    try {
      const isEditing = Boolean(editingMatchId);

      const url = isEditing
        ? `${API_URL}/api/admin/matches/${encodeURIComponent(editingMatchId)}`
        : `${API_URL}/api/admin/matches`;

      const response = await fetch(url, {
        method: isEditing ? "PUT" : "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify(payload)
      });

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(
          data.detail ||
          data.message ||
          "Unable to save match."
        );
      }

      await loadAdminData();

      setMatchActionMessage(
        data.message ||
        (isEditing
          ? "Match updated successfully."
          : "Match created successfully.")
      );

      resetMatchForm();

    } catch (err) {
      setMatchActionError(err.message);
    } finally {
      setSavingMatch(false);
    }
  }

  async function deleteMatch(item) {
    const id = getMatchIdFromItem(item);

    if (!id) {
      setMatchActionError("Invalid match ID.");
      return;
    }

    if (!window.confirm(`Delete match ${id}?`)) return;

    setMatchActionMessage("");
    setMatchActionError("");

    try {
      const response = await fetch(
        `${API_URL}/api/admin/matches/${encodeURIComponent(id)}`,
        {
          method: "DELETE",
          headers: getAdminHeaders()
        }
      );

      const data = await readResponse(response);

      if (!response.ok) {
        throw new Error(
          data.detail || data.message || "Unable to delete match."
        );
      }

      if (editingMatchId === id) resetMatchForm();

      setMatchActionMessage(
        data.message || "Match deleted successfully."
      );

      await loadAdminData();

    } catch (err) {
      setMatchActionError(err.message);
    }
  }

  const filteredUsers = users.filter(item => {
    const search = searchUser.toLowerCase();

    const name = String(item.name || "").toLowerCase();
    const email = String(item.email || "").toLowerCase();
    const role = String(item.role || "user").toLowerCase();

    const matchesSearch =
      name.includes(search) ||
      email.includes(search) ||
      role.includes(search);

    const matchesRole =
      roleFilter === "all" || role === roleFilter;

    return matchesSearch && matchesRole;
  });

  if (loading) {
    return <h2 className="message">Loading Admin Dashboard...</h2>;
  }

  if (error) {
    return (
      <div className="app">
        <nav className="navbar">
          <h1>KRIKBUZZ <span>ADMIN</span></h1>
        </nav>

        <main className="container">
          <h2 className="section-title">Admin Dashboard</h2>
          <p className="prediction-message">{error}</p>

          <button
            className="prediction-submit"
            onClick={() => navigate("/login")}
          >
            Go to Login
          </button>

          <button
            className="prediction-submit"
            onClick={() => navigate("/")}
          >
            Back to Home
          </button>
        </main>
      </div>
    );
  }

  const stats = dashboard?.statistics || {};

  return (
    <div className="app">
      <nav className="navbar">
        <h1>KRIKBUZZ <span>ADMIN</span></h1>

        <div className="nav-links">
          <Link to="/">Home</Link>
          <Link to="/leaderboard">Leaderboard</Link>
          <Link to="/chat">Fan Chat</Link>
          <Link to="/ask">Ask Match</Link>
        </div>

        <button className="login-btn" onClick={handleLogout}>
          Logout
        </button>
      </nav>

      <main className="container">
        <h2 className="section-title">Admin Dashboard</h2>

        <p className="subtitle">
          Welcome, {dashboard?.admin?.name || "Admin"}
        </p>

        <section className="info-grid">
          <div className="info-card">
            <h3>Total Users</h3>
            <h2>{stats.total_users ?? users.length}</h2>
          </div>

          <div className="info-card">
            <h3>Total Matches</h3>
            <h2>{stats.total_matches ?? matches.length}</h2>
          </div>

          <div className="info-card">
            <h3>Total Predictions</h3>
            <h2>{stats.total_predictions ?? predictions.length}</h2>
          </div>

          <div className="info-card">
            <h3>Chat Messages</h3>
            <h2>{stats.total_chat_messages ?? chatMessages.length}</h2>
          </div>

          <div className="info-card">
            <h3>Over Predictions</h3>
            <h2>{stats.total_over_predictions ?? overPredictions.length}</h2>
          </div>

          <div className="info-card">
            <h3>Scored Predictions</h3>
            <h2>
              {stats.scored_predictions ??
                overPredictions.filter(item => item.scored).length}
            </h2>
          </div>

          <div className="info-card">
            <h3>Pending Predictions</h3>
            <h2>
              {stats.pending_predictions ??
                overPredictions.filter(item => !item.scored).length}
            </h2>
          </div>
        </section>

        {/* USER MANAGEMENT */}

        <h2 className="section-title">User Management</h2>

        <section className="commentary">
          <h3>Total Registered Users: {users.length}</h3>
          <p>Showing {filteredUsers.length} users</p>

          <input
            type="text"
            placeholder="Search by name, email or role..."
            value={searchUser}
            onChange={event => setSearchUser(event.target.value)}
            style={{
              width: "100%",
              padding: "13px",
              marginBottom: "15px",
              borderRadius: "8px",
              border: "1px solid #334155",
              background: "#101c2e",
              color: "white"
            }}
          />

          <div
            style={{
              display: "flex",
              gap: "10px",
              flexWrap: "wrap",
              marginBottom: "20px"
            }}
          >
            {[
              { label: "All Users", value: "all" },
              { label: "Admins", value: "admin" },
              { label: "Normal Users", value: "user" }
            ].map(filter => (
              <button
                key={filter.value}
                type="button"
                onClick={() => setRoleFilter(filter.value)}
                style={{
                  padding: "9px 16px",
                  borderRadius: "7px",
                  border: "1px solid #334155",
                  cursor: "pointer",
                  background:
                    roleFilter === filter.value ? "#1457d9" : "#18263a",
                  color: "white"
                }}
              >
                {filter.label}
              </button>
            ))}
          </div>

          {filteredUsers.length === 0 ? (
            <p>No matching users found.</p>
          ) : (
            filteredUsers.map((item, index) => {
              const role = String(item.role || "user").toLowerCase();

              return (
                <div
                  className="ball-item"
                  key={item.email || item._id || index}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "15px",
                    flexWrap: "wrap",
                    marginBottom: "12px"
                  }}
                >
                  <div className="ball-number">{index + 1}</div>

                  <div className="ball-details">
                    <h3>{item.name || "Unnamed User"}</h3>
                    <p>{item.email || "No email available"}</p>
                  </div>

                  <strong>{role.toUpperCase()}</strong>
                </div>
              );
            })
          )}
        </section>

        {/* MATCH MANAGEMENT */}

        <h2 className="section-title">Match Management</h2>

        <section className="commentary">
          <h3>
            {editingMatchId
              ? `Edit Match: ${editingMatchId}`
              : "Create New Match"}
          </h3>

          <form
            onSubmit={saveMatch}
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
              gap: "12px",
              marginTop: "16px"
            }}
          >
            <input
              type="text"
              placeholder="Match ID"
              value={matchForm.match_id}
              onChange={event =>
                setMatchForm(previous => ({
                  ...previous,
                  match_id: event.target.value
                }))
              }
              disabled={Boolean(editingMatchId)}
              required
            />

            <input
              type="text"
              placeholder="Team 1"
              value={matchForm.team1}
              onChange={event =>
                setMatchForm(previous => ({
                  ...previous,
                  team1: event.target.value
                }))
              }
              required
            />

            <input
              type="text"
              placeholder="Team 2"
              value={matchForm.team2}
              onChange={event =>
                setMatchForm(previous => ({
                  ...previous,
                  team2: event.target.value
                }))
              }
              required
            />

            <input
              type="text"
              placeholder="Venue"
              value={matchForm.venue}
              onChange={event =>
                setMatchForm(previous => ({
                  ...previous,
                  venue: event.target.value
                }))
              }
            />

            <select
              value={matchForm.status}
              onChange={event =>
                setMatchForm(previous => ({
                  ...previous,
                  status: event.target.value
                }))
              }
              style={{
                padding: "12px",
                borderRadius: "8px",
                background: "#101c2e",
                color: "white",
                border: "1px solid #334155"
              }}
            >
              <option value="UPCOMING">UPCOMING</option>
              <option value="LIVE">LIVE</option>
              <option value="COMPLETED">COMPLETED</option>
            </select>

            <input
              type="text"
              placeholder="Start time"
              value={matchForm.start_time}
              onChange={event =>
                setMatchForm(previous => ({
                  ...previous,
                  start_time: event.target.value
                }))
              }
            />

            <div
              style={{
                display: "flex",
                gap: "10px",
                flexWrap: "wrap",
                gridColumn: "1 / -1"
              }}
            >
              <button
                type="submit"
                className="prediction-submit"
                disabled={savingMatch}
              >
                {savingMatch
                  ? "Saving..."
                  : editingMatchId
                  ? "Update Match"
                  : "Create Match"}
              </button>

              {editingMatchId && (
                <button
                  type="button"
                  className="login-btn"
                  onClick={resetMatchForm}
                >
                  Cancel Edit
                </button>
              )}
            </div>
          </form>

          {matchActionMessage && (
            <p className="prediction-message" role="status">
              {matchActionMessage}
            </p>
          )}

          {matchActionError && (
            <p className="prediction-message" role="alert">
              {matchActionError}
            </p>
          )}
        </section>

        <section className="commentary">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "12px",
              flexWrap: "wrap"
            }}
          >
            <h3>All Matches ({matches.length})</h3>

            <button
              type="button"
              className="login-btn"
              onClick={loadAdminData}
            >
              Refresh List
            </button>
          </div>

          {matches.length === 0 ? (
            <p>No matches found. Create your first match above.</p>
          ) : (
            matches.map((item, index) => {
              const id = getMatchIdFromItem(item);

              return (
                <div
                  className="ball-item"
                  key={id || index}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "14px",
                    flexWrap: "wrap",
                    marginBottom: "12px"
                  }}
                >
                  <div className="ball-details">
                    <h3>
                      {item.team1 || "Team 1"} vs {item.team2 || "Team 2"}
                    </h3>

                    <p>Match ID: {id}</p>
                    <p>Venue: {item.venue || "Not specified"}</p>
                    <small>
                      Status: {item.status || "Unknown"} |
                      Overs: {item.overs ?? "-"}
                    </small>
                  </div>

                  <div style={{ display: "flex", gap: "8px" }}>
                    <button
                      type="button"
                      className="login-btn"
                      onClick={() => editMatch(item)}
                    >
                      Edit
                    </button>

                    <button
                      type="button"
                      onClick={() => deleteMatch(item)}
                      style={{
                        padding: "10px 14px",
                        border: "0",
                        borderRadius: "7px",
                        background: "#991b1b",
                        color: "white",
                        cursor: "pointer"
                      }}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </section>

        {/* WINNER PREDICTION MANAGEMENT */}

        <h2 className="section-title">Prediction Management</h2>

        <section className="commentary">
          {predictions.length === 0 ? (
            <p>No predictions found.</p>
          ) : (
            predictions.map((item, index) => (
              <div
                className="ball-item"
                key={item.prediction_id || index}
              >
                <div className="ball-details">
                  <h3>{item.user_name || "User Prediction"}</h3>
                  <p>Match: {item.match_id}</p>
                  <p>Predicted Winner: {item.predicted_winner}</p>
                  <small>Points: {item.points ?? 0}</small>
                </div>
              </div>
            ))
          )}
        </section>

        {/* OVER PREDICTION MANAGEMENT */}

        <h2 className="section-title">Over Prediction Management</h2>

        <section className="commentary">
          {overPredictions.length === 0 ? (
            <p>No over predictions found.</p>
          ) : (
            overPredictions.map((item, index) => (
              <div
                className="ball-item"
                key={`${item.match_id}-${item.innings}-${item.over}-${item.user_id}-${index}`}
                style={{ marginBottom: "12px" }}
              >
                <div className="ball-details">
                  <h3>{item.user_name || "User"}</h3>
                  <p>Match: {item.match_id || "-"}</p>
                  <p>
                    Innings: {item.innings ?? "-"} |
                    Over: {item.over ?? "-"}
                  </p>
                  <p>Prediction: {item.bucket || "-"}</p>
                  <p>Actual Runs: {item.actual_runs ?? "Pending"}</p>
                  <p>Actual Range: {item.actual_bucket || "Pending"}</p>
                  <small>
                    {item.scored
                      ? `Scored · ${item.points ?? 0} points`
                      : "Pending scoring"}
                  </small>
                </div>
              </div>
            ))
          )}
        </section>

        {/* CHAT MODERATION VIEW */}

        <h2 className="section-title">Fan Chat Moderation View</h2>

        <section className="commentary">
          {chatMessages.length === 0 ? (
            <p>No chat messages found.</p>
          ) : (
            chatMessages.map((item, index) => (
              <div
                className="ball-item"
                key={`${item.user_id || "user"}-${item.created_at || index}`}
                style={{ marginBottom: "12px" }}
              >
                <div className="ball-details">
                  <h3>{item.user_name || "Unknown User"}</h3>
                  <p>{item.message || ""}</p>
                  <small>
                    Match: {item.match_id || "-"} ·{" "}
                    {item.created_at
                      ? new Date(item.created_at).toLocaleString()
                      : ""}
                  </small>
                </div>
              </div>
            ))
          )}
        </section>

        <button
          className="prediction-submit"
          onClick={() => navigate("/")}
        >
          Back to Home
        </button>
      </main>
    </div>
  );
}

export default App;
