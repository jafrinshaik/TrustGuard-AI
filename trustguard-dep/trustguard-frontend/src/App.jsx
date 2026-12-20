import { AnimatePresence } from 'framer-motion';
import { Route, Routes, useLocation } from 'react-router-dom';
import Background from './components/Background';
import { BloomPage, BloomRing, useBloomOrigin } from './components/Bloom';
import Layout from './components/Layout';
import Home from './pages/Home';
import Cases from './pages/Cases';
import CaseDetail from './pages/CaseDetail';
import Analyze from './pages/Analyze';
import History from './pages/History';
import Pipeline from './pages/Pipeline';
import Records from './pages/Records';
import Admin from './pages/Admin';

export default function App() {
  useBloomOrigin();
  const location = useLocation();
  return (
    <>
      <Background />
      <Layout>
        <AnimatePresence mode="wait" onExitComplete={() => window.scrollTo(0, 0)}>
          <BloomPage key={location.pathname}>
            <Routes location={location}>
              <Route path="/" element={<Home />} />
              <Route path="/cases" element={<Cases />} />
              <Route path="/cases/:id" element={<CaseDetail />} />
              <Route path="/analyze" element={<Analyze />} />
              <Route path="/history" element={<History />} />
              <Route path="/pipeline" element={<Pipeline />} />
              <Route path="/records" element={<Records />} />
              <Route path="/admin" element={<Admin />} />
              <Route path="*" element={<div className="page"><h1>Page not found</h1></div>} />
            </Routes>
          </BloomPage>
        </AnimatePresence>
      </Layout>
      <BloomRing routeKey={location.pathname} />
    </>
  );
}
