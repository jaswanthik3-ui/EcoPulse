import { useEffect, useState } from 'react';
import { BookOpen, CheckCircle2, HelpCircle, Lightbulb, Video, X } from 'lucide-react';
import { fetchKnowledgeHub } from '../api/client.js';
import { EmptyState, ErrorState, LoadingSkeleton } from './ui/Primitives.jsx';

function KnowledgeHubPage({ onAuthError }) {
  const [tab, setTab] = useState('articles');
  const [data, setData] = useState({ articles: [], quick_facts: [], quizzes: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeArticle, setActiveArticle] = useState(null);
  const [quizAnswers, setQuizAnswers] = useState({});

  useEffect(() => {
    fetchKnowledgeHub()
      .then((res) => setData(res))
      .catch((err) => {
        if (err?.response?.status === 401) {
          onAuthError?.();
          return;
        }
        setError(err?.response?.data?.detail || 'Unable to load knowledge hub.');
      })
      .finally(() => setLoading(false));
  }, [onAuthError]);

  if (loading) return <LoadingSkeleton label="Loading EcoPulse knowledge library..." />;
  if (error) return <ErrorState message={error} />;

  return (
    <div className="space-y-6">
      <section className="eco-card p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-extrabold text-slate-900 flex items-center gap-2">
            <BookOpen className="text-eco-600" size={22} />
            Sustainability Knowledge Hub
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Curated guides directly powering EcoPulse&apos;s FAISS + Hugging Face RAG sustainability assistant.
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-eco-50 border border-eco-100 p-1 shrink-0">
          {[
            { id: 'articles', label: 'Articles' },
            { id: 'facts', label: 'Quick Facts' },
            { id: 'quizzes', label: 'Quizzes' },
            { id: 'videos', label: 'Videos' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                tab === t.id ? 'bg-white text-eco-700 shadow-sm' : 'text-slate-600'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </section>

      {tab === 'articles' && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {data.articles.map((art) => (
            <article key={art.id} className="eco-card p-6 flex flex-col justify-between gap-4">
              <div>
                <span className="inline-block rounded-full bg-eco-100 text-eco-800 px-2.5 py-0.5 text-[10px] font-bold uppercase">
                  {art.category}
                </span>
                <h3 className="font-bold text-slate-900 mt-3 text-base leading-snug">
                  {art.title}
                </h3>
                <p className="text-xs text-slate-500 mt-2 leading-relaxed">
                  {art.summary}
                </p>
              </div>
              <div className="flex items-center justify-between pt-3 border-t border-slate-100">
                <span className="text-[10px] text-slate-400 truncate">{art.filename}</span>
                <button
                  type="button"
                  onClick={() => setActiveArticle(art)}
                  className="text-xs font-bold text-eco-700 hover:underline shrink-0"
                >
                  Read More →
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      {tab === 'facts' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.quick_facts.map((fact, idx) => (
            <div key={idx} className="eco-card p-5 flex items-start gap-3">
              <div className="p-2 rounded-xl bg-amber-100 text-amber-600 shrink-0">
                <Lightbulb size={18} />
              </div>
              <p className="text-sm text-slate-700 leading-relaxed">{fact}</p>
            </div>
          ))}
        </div>
      )}

      {tab === 'quizzes' && (
        <div className="space-y-4">
          {data.quizzes.map((q, idx) => {
            const picked = quizAnswers[q.id];
            const isCorrect = picked === q.answer_index;
            return (
              <div key={q.id} className="eco-card p-6 space-y-3">
                <div className="flex items-center gap-2 text-xs font-bold text-eco-700">
                  <HelpCircle size={15} /> Question {idx + 1} · Source: {q.source}
                </div>
                <p className="font-bold text-slate-900">{q.question}</p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {q.options.map((opt, optIdx) => (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => setQuizAnswers((p) => ({ ...p, [q.id]: optIdx }))}
                      className={`rounded-xl border px-3 py-2 text-xs font-medium transition ${
                        picked === optIdx
                          ? optIdx === q.answer_index
                            ? 'bg-emerald-50 border-emerald-400 text-emerald-800 font-bold'
                            : 'bg-red-50 border-red-300 text-red-700'
                          : 'bg-white border-eco-100 hover:bg-eco-50 text-slate-700'
                      }`}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
                {picked !== undefined && (
                  <p className={`text-xs font-semibold flex items-center gap-1 ${isCorrect ? 'text-emerald-700' : 'text-red-600'}`}>
                    {isCorrect ? <><CheckCircle2 size={14} /> Correct!</> : 'Not quite — try another option.'}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}

      {tab === 'videos' && (
        <EmptyState
          icon={Video}
          title="No external videos bundled"
          description="EcoPulse only displays curated, locally verified learning content to avoid broken or fabricated external links. Explore the Articles, Quick Facts, and Quizzes tabs backed by the RAG knowledge base."
        />
      )}

      {/* Article Reader Modal */}
      {activeArticle && (
        <div className="fixed inset-0 z-50 bg-forest-950/50 backdrop-blur-[2px] flex items-center justify-center p-4">
          <div className="bg-white rounded-[22px] max-w-2xl w-full max-h-[82vh] overflow-y-auto p-6 md:p-8 shadow-soft border border-eco-100">
            <div className="flex items-start justify-between gap-4 mb-4">
              <div>
                <span className="text-[11px] font-bold uppercase text-eco-700">{activeArticle.filename}</span>
                <h3 className="text-xl font-extrabold text-slate-900 mt-1">{activeArticle.title}</h3>
              </div>
              <button
                type="button"
                onClick={() => setActiveArticle(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100"
                aria-label="Close article"
              >
                <X size={20} />
              </button>
            </div>
            <div className="text-sm text-slate-700 whitespace-pre-line leading-relaxed">
              {activeArticle.content}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default KnowledgeHubPage;
