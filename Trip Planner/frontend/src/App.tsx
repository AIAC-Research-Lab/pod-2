import { AnimatePresence, motion } from "framer-motion";
import {
  BedDouble,
  Compass,
  Home,
  Map,
  MessageCircle,
  Plane,
  Wallet,
} from "lucide-react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import HomePage from "./pages/Home";
import PlanTripPage from "./pages/PlanTrip";
import ExplorePage from "./pages/Explore";
import TransportPage from "./pages/Transport";
import StaysPage from "./pages/Stays";
import ItineraryPage from "./pages/Itinerary";
import BudgetPage from "./pages/Budget";
import MyTripsPage from "./pages/MyTrips";
import AssistantPage from "./pages/AIChat";

const navigation = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/plan", label: "Plan a trip", icon: Plane },
  { to: "/explore", label: "Explore", icon: Compass },
  { to: "/transport", label: "Transport", icon: Map },
  { to: "/stays", label: "Stays", icon: BedDouble },
  { to: "/trips", label: "My trips", icon: Wallet },
];

export default function App() {
  const location = useLocation();

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="brand" aria-label="Fieldnotes home">
          <span className="brand-mark">f.</span>
          <span>fieldnotes<span className="brand-dot">.</span></span>
        </NavLink>
        <nav className="main-nav" aria-label="Main navigation">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => isActive ? "nav-link active" : "nav-link"}>
              <Icon size={16} aria-hidden="true" />
              {label}
            </NavLink>
          ))}
        </nav>
        <NavLink to="/assistant" className="assistant-link">
          <MessageCircle size={16} aria-hidden="true" />
          <span>AI assistant</span>
        </NavLink>
      </header>
      <main className="page-main">
        <AnimatePresence mode="wait">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 7 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.18 }}
          >
            <Routes location={location}>
              <Route path="/" element={<HomePage />} />
              <Route path="/plan" element={<PlanTripPage />} />
              <Route path="/explore" element={<ExplorePage />} />
              <Route path="/transport" element={<TransportPage />} />
              <Route path="/stays" element={<StaysPage />} />
              <Route path="/trips" element={<MyTripsPage />} />
              <Route path="/itinerary/:tripId" element={<ItineraryPage />} />
              <Route path="/budget/:tripId" element={<BudgetPage />} />
              <Route path="/assistant" element={<AssistantPage />} />
              <Route path="/assistant/:tripId" element={<AssistantPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </motion.div>
        </AnimatePresence>
      </main>
      <footer className="site-footer">
        <span>Thoughtful travel, made personal.</span>
        <span>Provider details are shown with their source and status.</span>
      </footer>
    </div>
  );
}
