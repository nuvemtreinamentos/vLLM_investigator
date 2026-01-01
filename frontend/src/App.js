import React, { useState, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Link, useParams } from 'react-router-dom';
import './App.css';

function CasesList() {
  const [cases, setCases] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch('http://localhost:8000/api/cases')
      .then(response => response.json())
      .then(data => {
        setCases(data);
        setLoading(false);
      })
      .catch(err => {
        setError(err.message);
        setLoading(false);
      });
  }, []);

  if (loading) return <div>Loading...</div>;
  if (error) return <div>Error: {error}</div>;

  return (
    <div>
      <h1>InvestigatorAgent Cases</h1>
      <table>
        <thead>
          <tr>
            <th>Case ID</th>
            <th>Status</th>
            <th>Created</th>
            <th>Decision</th>
            <th>Confidence</th>
            <th>Decided</th>
            <th>Inference Time</th>
          </tr>
        </thead>
        <tbody>
          {cases.map(caseItem => (
            <tr key={caseItem.id}>
              <td><Link to={`/case/${caseItem.id}`}>{caseItem.id}</Link></td>
              <td>{caseItem.status}</td>
              <td>{new Date(caseItem.created_at).toLocaleString()}</td>
              <td>{caseItem.decision || '—'}</td>
              <td>{caseItem.confidence ? caseItem.confidence.toFixed(2) : '—'}</td>
              <td>{caseItem.decided_at ? new Date(caseItem.decided_at).toLocaleString() : '—'}</td>
              <td>{caseItem.inference_time_seconds ? `${caseItem.inference_time_seconds.toFixed(2)}s` : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CaseDetail() {
  const { caseId } = useParams();
  const [caseData, setCaseData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    console.log(`Fetching case ${caseId}`);
    fetch(`http://localhost:8000/api/cases/${caseId}`)
      .then(response => {
        console.log('Response status:', response.status);
        return response.json();
      })
      .then(data => {
        console.log('Data received:', data);
        setCaseData(data);
        setLoading(false);
      })
      .catch(err => {
        console.error('Fetch error:', err);
        setError(err.message);
        setLoading(false);
      });
  }, [caseId]);

  if (loading) return <div>Loading...</div>;
  if (error) return <div>Error: {error}</div>;

  return (
    <div>
      <h1>Case {caseData.id}</h1>
      <p>Status: {caseData.status}</p>
      <p>Created: {new Date(caseData.created_at).toLocaleString()}</p>
      {caseData.image_path && <img src={`http://localhost:8000${caseData.image_path}`} alt="Case" style={{maxWidth: '100%'}} />}
      <h2>Transactions</h2>
      <ul>
        {caseData.transactions.map(tx => (
          <li key={tx.id}>
            {tx.occurred_at} - {tx.product_name} x{tx.quantity} @ ${tx.price}
          </li>
        ))}
      </ul>
      {caseData.decision && (
        <div>
          <h2>Decision</h2>
          <p>Decision: {caseData.decision.decision}</p>
          <p>Confidence: {caseData.decision.confidence}</p>
          <p>Reasoning: {caseData.decision.reasoning}</p>
          <p>Model: {caseData.decision.model}</p>
          <p>Inference Time: {caseData.decision.inference_time_seconds ? `${caseData.decision.inference_time_seconds.toFixed(2)}s` : 'N/A'}</p>
        </div>
      )}
      <Link to="/">Back to Cases</Link>
    </div>
  );
}

function App() {
  return (
    <Router>
      <div className="App">
        <Routes>
          <Route path="/" element={<CasesList />} />
          <Route path="/case/:caseId" element={<CaseDetail />} />
        </Routes>
      </div>
    </Router>
  );
}

export default App;
