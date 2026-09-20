import { useEffect, useState } from "react";
import {
  BookOpen,
  Check,
  ChevronRight,
  FileText,
  Mic,
  Sparkles,
  X,
} from "lucide-react";
import AuthPage from "./AuthPage";

const learningSteps = [
  {
    number: "01",
    Icon: Mic,
    title: "Capture the lecture",
    description:
      "Record audio from an online class and keep each lecture organised under the right subject.",
  },
  {
    number: "02",
    Icon: Sparkles,
    title: "Understand the ideas",
    description:
      "Turn saved lecture content into clear summaries, key concepts, important terms, and formulas.",
  },
  {
    number: "03",
    Icon: BookOpen,
    title: "Return when it matters",
    description:
      "Revisit transcripts, Smart Notes, and lecture references whenever it is time to revise.",
  },
];

const visionItems = [
  "Course-aware learning",
  "Multilingual accessibility",
  "Academic discovery",
];

export default function LandingPage() {
  const [authMode, setAuthMode] = useState(null);

  useEffect(() => {
    if (!authMode) return undefined;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const closeOnEscape = (event) => {
      if (event.key === "Escape") setAuthMode(null);
    };
    window.addEventListener("keydown", closeOnEscape);

    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [authMode]);

  const openAuth = (mode) => setAuthMode(mode);
  const closeAuth = () => setAuthMode(null);

  return (
    <div className="landing-page">
      <header className="landing-nav">
        <a className="landing-brand" href="#top" aria-label="SmartLecture.Ai home">
          <span className="landing-brand-mark" aria-hidden="true">
            <Sparkles size={16} />
          </span>
          SmartLecture<span>.Ai</span>
        </a>

        <nav className="landing-nav-links" aria-label="Homepage navigation">
          <a href="#how-it-works">How it works</a>
          <a href="#why-smartlecture">Why SmartLecture</a>
          <a href="#our-vision">Our vision</a>
        </nav>

        <button
          type="button"
          className="landing-sign-in"
          onClick={() => openAuth("login")}
        >
          Sign in
          <ChevronRight size={15} />
        </button>
      </header>

      <main id="top">
        <section className="landing-hero" aria-labelledby="landing-title">
          <div className="landing-hero-copy">
            <div className="landing-eyebrow">
              <span />
              A student-first AI study workspace
            </div>
            <h1 id="landing-title">
              Turn every lecture into learning that <em>stays with you.</em>
            </h1>
            <p className="landing-hero-text">
              Capture online lectures, preserve what was taught, and turn each session into
              structured Smart Notes—organised by subject and ready when it is time to revise.
            </p>

            <div className="landing-hero-actions">
              <button
                type="button"
                className="landing-primary-btn"
                onClick={() => openAuth("signup")}
              >
                Start learning
                <ChevronRight size={17} />
              </button>
              <a className="landing-secondary-btn" href="#how-it-works">
                See how it works
              </a>
            </div>

            <div className="landing-promises" aria-label="Product principles">
              <span><Check size={13} /> Lecture-first</span>
              <span><Check size={13} /> Student-controlled</span>
              <span><Check size={13} /> Source-linked</span>
            </div>
          </div>

          <div className="landing-visual" aria-label="SmartLecture learning flow">
            <div className="landing-visual-topline">
              <div>
                <span className="landing-visual-logo"><Sparkles size={13} /></span>
                <strong>SmartLecture</strong>
              </div>
              <span className="landing-visual-status">Study flow</span>
            </div>

            <div className="landing-context-row">
              <span>Lecture audio</span>
              <span>Key concepts</span>
              <span>Course resources</span>
            </div>

            <div className="landing-flow">
              <div className="landing-flow-node">
                <span className="landing-flow-icon"><Mic size={18} /></span>
                <small>01 · Capture</small>
                <strong>Online lecture</strong>
              </div>
              <div className="landing-flow-arrow" aria-hidden="true">
                <span />
                <ChevronRight size={16} />
              </div>
              <div className="landing-flow-node featured">
                <span className="landing-flow-icon"><Sparkles size={18} /></span>
                <small>02 · Understand</small>
                <strong>Smart Notes</strong>
              </div>
              <div className="landing-flow-arrow" aria-hidden="true">
                <span />
                <ChevronRight size={16} />
              </div>
              <div className="landing-flow-node">
                <span className="landing-flow-icon"><BookOpen size={18} /></span>
                <small>03 · Revisit</small>
                <strong>Focused revision</strong>
              </div>
            </div>

            <div className="landing-visual-foot">
              <FileText size={14} />
              <span>The original lecture stays within reach as you review.</span>
            </div>
          </div>
        </section>

        <section className="landing-section" id="how-it-works">
          <div className="landing-section-heading">
            <span className="landing-section-label">How it works</span>
            <h2>A clearer path from listening to understanding.</h2>
            <p>
              SmartLecture keeps the learning flow simple, so the technology supports your study
              instead of becoming another distraction.
            </p>
          </div>

          <div className="landing-steps">
            {learningSteps.map(({ number, Icon, title, description }) => (
              <article className="landing-step-card" key={number}>
                <div className="landing-step-card-top">
                  <span className="landing-step-icon"><Icon size={18} /></span>
                  <span className="landing-step-number">{number}</span>
                </div>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="landing-focus-section" id="why-smartlecture">
          <div className="landing-focus-copy">
            <span className="landing-section-label">Why SmartLecture</span>
            <h2>Built around real classes, not generic answers.</h2>
            <p>
              Your lecture remains the centre of the workspace. Notes stay connected to lecture
              references, while subjects and resources remain organised for later study.
            </p>
          </div>
          <div className="landing-focus-points">
            <span><FileText size={16} /> Student-visible lecture history</span>
            <span><Sparkles size={16} /> Structured, versioned Smart Notes</span>
            <span><BookOpen size={16} /> One workspace for every subject</span>
          </div>
        </section>

        <section className="landing-vision" id="our-vision">
          <div>
            <span className="landing-section-label">Our vision</span>
            <h2>One place for the full learning journey.</h2>
          </div>
          <div className="landing-vision-copy">
            <p>
              SmartLecture is growing toward a student-first workspace that brings lectures,
              course material, and reliable academic context together without losing sight of the
              original source.
            </p>
            <div className="landing-vision-tags">
              {visionItems.map((item) => <span key={item}>{item}</span>)}
            </div>
          </div>
        </section>

        <section className="landing-final-cta">
          <span className="landing-section-label">Ready when you are</span>
          <h2>Make the next lecture easier to revisit.</h2>
          <p>Start building a learning workspace around the classes you already attend.</p>
          <button
            type="button"
            className="landing-primary-btn"
            onClick={() => openAuth("signup")}
          >
            Start learning
            <ChevronRight size={17} />
          </button>
        </section>
      </main>

      <footer className="landing-footer">
        <a className="landing-brand" href="#top">
          <span className="landing-brand-mark" aria-hidden="true">
            <Sparkles size={14} />
          </span>
          SmartLecture<span>.Ai</span>
        </a>
        <p>A focused learning companion for students.</p>
      </footer>

      {authMode && (
        <div
          className="landing-auth-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeAuth();
          }}
        >
          <div
            className="landing-auth-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="auth-dialog-title"
          >
            <button
              type="button"
              className="landing-auth-close"
              onClick={closeAuth}
              aria-label="Close sign in"
            >
              <X size={18} />
            </button>
            <AuthPage key={authMode} initialMode={authMode} embedded />
          </div>
        </div>
      )}
    </div>
  );
}
