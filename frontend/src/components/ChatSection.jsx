import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Loader2,
  MessageSquare,
  Mic,
  MicOff,
  Pause,
  Play,
  Send,
  Sparkles,
  Square,
  User,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { askChatbot, fetchChatSources } from '../api/client.js';
import { EcoCoachBot } from './ui/Illustrations.jsx';

const STARTER_QUESTIONS = [
  'How can I reduce household electricity consumption?',
  'What are the best ways to reduce food waste and compost?',
  'What emission factors does EcoPulse use for petrol and diesel?',
  'How should I segregate plastic and household waste?',
];

const formatApiError = (error, fallback) => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((item) => item?.msg || 'Invalid input').join('; ');
  }
  return fallback;
};

const getSpeechRecognitionCtor = () => {
  if (typeof window === 'undefined') return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
};

function ChatSection({ onAuthError }) {
  const [sourcesMeta, setSourcesMeta] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // --- Voice Input (Browser Web Speech API) ---
  const recognitionRef = useRef(null);
  const speechSupported = Boolean(getSpeechRecognitionCtor());
  const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window;
  const [isListening, setIsListening] = useState(false);
  const [voiceError, setVoiceError] = useState('');

  // --- Voice Output (Browser SpeechSynthesis API) ---
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const [speakingMsgId, setSpeakingMsgId] = useState(null);
  const [isPaused, setIsPaused] = useState(false);

  const stopSpeech = useCallback(() => {
    if (ttsSupported) {
      window.speechSynthesis.cancel();
    }
    setSpeakingMsgId(null);
    setIsPaused(false);
  }, [ttsSupported]);

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore already-stopped errors.
      }
      recognitionRef.current = null;
    }
    setIsListening(false);
  }, []);

  const speakMessage = useCallback(
    (msgId, text) => {
      if (!ttsSupported) {
        setVoiceError('Text-to-speech playback is not supported in this browser.');
        return;
      }
      if (!voiceEnabled) return;

      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(String(text || ''));
      utterance.rate = 1.0;
      utterance.onend = () => {
        setSpeakingMsgId(null);
        setIsPaused(false);
      };
      utterance.onerror = () => {
        setSpeakingMsgId(null);
        setIsPaused(false);
      };
      setSpeakingMsgId(msgId);
      setIsPaused(false);
      window.speechSynthesis.speak(utterance);
    },
    [ttsSupported, voiceEnabled]
  );

  const pauseSpeech = () => {
    if (!ttsSupported) return;
    window.speechSynthesis.pause();
    setIsPaused(true);
  };

  const resumeSpeech = () => {
    if (!ttsSupported) return;
    window.speechSynthesis.resume();
    setIsPaused(false);
  };

  const startListening = () => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceError('Voice input (Web Speech API) is not supported in this browser. Please type your question.');
      return;
    }
    stopSpeech();
    setVoiceError('');
    try {
      const recognition = new Ctor();
      recognition.lang = 'en-IN';
      recognition.interimResults = true;
      recognition.continuous = false;

      const baseText = question.trim();
      recognition.onresult = (event) => {
        let transcript = '';
        for (let i = 0; i < event.results.length; i += 1) {
          transcript += event.results[i][0].transcript;
        }
        setQuestion(baseText ? `${baseText} ${transcript}`.trim() : transcript.trim());
      };
      recognition.onerror = (event) => {
        const code = event?.error;
        if (code === 'not-allowed' || code === 'service-not-allowed') {
          setVoiceError('Microphone permission denied. Allow microphone access in your browser settings to use voice input.');
        } else if (code === 'no-speech') {
          setVoiceError('No speech detected. Try speaking again closer to the microphone.');
        } else {
          setVoiceError(`Voice recognition error (${code || 'unavailable'}). You can type your question instead.`);
        }
        setIsListening(false);
        recognitionRef.current = null;
      };
      recognition.onend = () => {
        setIsListening(false);
        recognitionRef.current = null;
      };

      recognitionRef.current = recognition;
      setIsListening(true);
      recognition.start();
    } catch {
      setVoiceError('Unable to start microphone recognition. Please type your question instead.');
      setIsListening(false);
    }
  };

  useEffect(() => {
    fetchChatSources()
      .then((data) => setSourcesMeta(data))
      .catch((err) => {
        if (err?.response?.status === 401) {
          onAuthError?.();
        }
      });

    return () => {
      stopListening();
      stopSpeech();
    };
  }, [onAuthError, stopListening, stopSpeech]);

  const sendQuestion = async (rawQuestion) => {
    stopListening();
    const trimmed = String(rawQuestion || '').trim();
    if (trimmed.length < 2) {
      setError('Please enter a sustainability question (at least 2 characters).');
      return;
    }

    setError('');
    setQuestion('');
    setMessages((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: 'user', text: trimmed },
    ]);
    setLoading(true);

    try {
      const response = await askChatbot(trimmed, 4);
      const assistantId = `a-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        {
          id: assistantId,
          role: 'assistant',
          text: response.answer,
          grounded: response.grounded,
          sources: response.sources || [],
          followUps: response.follow_up_questions || [],
          model: response.model,
        },
      ]);
      if (autoSpeak && voiceEnabled && ttsSupported) {
        speakMessage(assistantId, response.answer);
      }
      if (!sourcesMeta?.index_ready) {
        fetchChatSources()
          .then((data) => setSourcesMeta(data))
          .catch(() => {});
      }
    } catch (err) {
      if (err?.response?.status === 401) {
        onAuthError?.();
        return;
      }
      setError(
        formatApiError(
          err,
          'Unable to get an answer from the sustainability chatbot right now.'
        )
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    sendQuestion(question);
  };

  return (
    <div className="space-y-5">
      {/* Header with Voice Preferences */}
      <section className="bg-white border border-slate-100 rounded-2xl p-5 shadow-sm flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <MessageSquare className="text-green-700" size={20} />
            <h3 className="text-xl font-bold text-slate-900">
              EcoPulse RAG Sustainability Assistant
            </h3>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Answers grounded in curated sustainability documents via FAISS &amp; Groq AI. Voice uses your browser&apos;s built-in Speech API (no audio is sent to EcoPulse servers; browser recognition may use your browser vendor&apos;s speech service).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {ttsSupported && (
            <>
              <button
                type="button"
                data-testid="voice-toggle-btn"
                onClick={() => {
                  const next = !voiceEnabled;
                  setVoiceEnabled(next);
                  if (!next) stopSpeech();
                }}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                  voiceEnabled
                    ? 'bg-eco-50 border-eco-200 text-eco-800'
                    : 'bg-slate-50 border-slate-200 text-slate-500'
                }`}
              >
                {voiceEnabled ? <Volume2 size={14} /> : <VolumeX size={14} />}
                Voice {voiceEnabled ? 'On' : 'Off'}
              </button>

              <label className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoSpeak}
                  disabled={!voiceEnabled}
                  onChange={(e) => setAutoSpeak(e.target.checked)}
                  className="rounded border-slate-300 text-eco-600 focus:ring-eco-500"
                />
                Auto Speak
              </label>
            </>
          )}

          {sourcesMeta && (
            <div className="inline-flex items-center gap-1.5 rounded-xl bg-eco-50 border border-eco-100 px-3 py-1.5 text-xs text-eco-800">
              <BookOpen size={14} />
              <span>{sourcesMeta.documents?.length || 0} docs · {sourcesMeta.total_chunks || 0} chunks</span>
            </div>
          )}

          {messages.length > 0 && (
            <button
              type="button"
              onClick={() => {
                stopSpeech();
                setMessages([]);
              }}
              className="eco-btn-secondary py-1.5 px-3 text-xs"
            >
              Clear
            </button>
          )}
        </div>
      </section>

      {/* Active Playback Controls Bar */}
      {speakingMsgId && (
        <div
          data-testid="voice-playback-bar"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-eco-200 bg-eco-50 px-4 py-2.5 text-xs text-eco-900"
        >
          <span className="font-semibold flex items-center gap-2">
            <Volume2 size={15} className="text-eco-600" />
            {isPaused ? 'Voice playback paused' : 'Reading response aloud...'}
          </span>
          <div className="flex items-center gap-2">
            {isPaused ? (
              <button type="button" onClick={resumeSpeech} className="inline-flex items-center gap-1 rounded-lg bg-eco-600 text-white px-3 py-1 font-bold hover:bg-eco-700">
                <Play size={12} /> Resume
              </button>
            ) : (
              <button type="button" onClick={pauseSpeech} className="inline-flex items-center gap-1 rounded-lg bg-white border border-eco-200 px-3 py-1 font-bold text-eco-800 hover:bg-eco-100">
                <Pause size={12} /> Pause
              </button>
            )}
            <button type="button" onClick={stopSpeech} className="inline-flex items-center gap-1 rounded-lg bg-white border border-rose-200 px-3 py-1 font-bold text-rose-700 hover:bg-rose-50">
              <Square size={12} /> Stop
            </button>
          </div>
        </div>
      )}

      {/* Main Chat Container */}
      <section className="bg-white border border-slate-100 rounded-2xl shadow-sm flex flex-col min-h-[26rem]">
        <div className="flex-1 p-5 space-y-4 overflow-y-auto max-h-[32rem]" data-testid="chat-messages">
          {messages.length === 0 ? (
            <div className="text-center py-6 space-y-4">
              <div className="mx-auto flex justify-center">
                <EcoCoachBot className="w-24 h-24" />
              </div>
              <div>
                <h4 className="font-bold text-slate-900 text-lg">
                  Ask a sustainability question
                </h4>
                <p className="text-xs text-slate-500 mt-1 max-w-md mx-auto">
                  Type or tap the microphone button to speak. Every response retrieves relevant sections from EcoPulse&apos;s knowledge base.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2 max-w-2xl mx-auto">
                {STARTER_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => sendQuestion(q)}
                    disabled={loading}
                    className="rounded-xl border border-green-200 bg-green-50/70 hover:bg-green-100 px-3 py-1.5 text-xs font-medium text-green-800 transition text-left"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex gap-3 ${
                  msg.role === 'user' ? 'justify-end' : 'justify-start'
                }`}
              >
                {msg.role === 'assistant' && (
                  <div className="w-8 h-8 rounded-xl bg-green-100 text-green-700 flex items-center justify-center shrink-0 mt-0.5">
                    <Sparkles size={16} />
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl p-4 space-y-2.5 text-sm ${
                    msg.role === 'user'
                      ? 'bg-green-700 text-white'
                      : 'bg-slate-50 border border-slate-200 text-slate-800'
                  }`}
                >
                  <p className="whitespace-pre-line leading-relaxed">{msg.text}</p>

                  {msg.role === 'assistant' && (
                    <div className="space-y-2 pt-2 border-t border-slate-200/80">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`rounded-full px-2 py-0.5 font-semibold ${
                              msg.grounded
                                ? 'bg-emerald-100 text-emerald-800'
                                : 'bg-amber-100 text-amber-800'
                            }`}
                          >
                            {msg.grounded ? 'Grounded in Knowledge Base' : 'Outside Knowledge Base'}
                          </span>
                          {msg.model && <span className="text-slate-400">{msg.model}</span>}
                        </div>

                        {ttsSupported && voiceEnabled && (
                          <div className="flex items-center gap-1">
                            {speakingMsgId === msg.id ? (
                              <>
                                {isPaused ? (
                                  <button type="button" onClick={resumeSpeech} aria-label="Resume response" className="rounded-lg bg-eco-600 text-white px-2 py-1 text-[10px] font-bold inline-flex items-center gap-1">
                                    <Play size={11} /> Resume
                                  </button>
                                ) : (
                                  <button type="button" onClick={pauseSpeech} aria-label="Pause response" className="rounded-lg bg-white border border-eco-200 px-2 py-1 text-[10px] font-bold text-eco-800 inline-flex items-center gap-1">
                                    <Pause size={11} /> Pause
                                  </button>
                                )}
                                <button type="button" onClick={stopSpeech} aria-label="Stop response" className="rounded-lg bg-white border border-rose-200 px-2 py-1 text-[10px] font-bold text-rose-700 inline-flex items-center gap-1">
                                  <Square size={11} /> Stop
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                onClick={() => speakMessage(msg.id, msg.text)}
                                aria-label="Listen to response"
                                className="rounded-lg bg-white border border-eco-200 hover:bg-eco-50 px-2 py-1 text-[10px] font-bold text-eco-800 inline-flex items-center gap-1"
                              >
                                <Volume2 size={11} /> Listen
                              </button>
                            )}
                          </div>
                        )}
                      </div>

                      {msg.sources?.length > 0 && (
                        <div className="space-y-1.5" data-testid="chat-sources">
                          <p className="text-[11px] font-semibold text-slate-500 uppercase tracking-wide">
                            Sources Cited
                          </p>
                          <div className="flex flex-wrap gap-1.5">
                            {msg.sources.map((src, idx) => (
                              <span
                                key={`${src.document}-${idx}`}
                                title={src.excerpt}
                                className="inline-flex items-center gap-1 rounded-lg bg-white border border-slate-200 px-2 py-1 text-[11px] text-slate-700"
                              >
                                <BookOpen size={11} className="text-green-700" />
                                <span className="font-medium">{src.document}</span>
                                <span className="text-slate-400">· {src.section}</span>
                                <span className="text-emerald-700 font-semibold">
                                  ({Math.round((src.score || 0) * 100)}%)
                                </span>
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {msg.followUps?.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {msg.followUps.map((fq) => (
                            <button
                              key={fq}
                              type="button"
                              onClick={() => sendQuestion(fq)}
                              disabled={loading}
                              className="rounded-lg border border-green-200 bg-white hover:bg-green-50 px-2.5 py-1 text-[11px] font-medium text-green-700 transition"
                            >
                              {fq}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {msg.role === 'user' && (
                  <div className="w-8 h-8 rounded-xl bg-slate-200 text-slate-700 flex items-center justify-center shrink-0 mt-0.5">
                    <User size={16} />
                  </div>
                )}
              </div>
            ))
          )}

          {loading && (
            <div className="flex items-center gap-2 text-sm text-slate-500 pl-11">
              <Loader2 size={16} className="animate-spin text-green-700" />
              Searching knowledge base and generating grounded answer...
            </div>
          )}
        </div>

        {/* Input bar with Microphone Voice Input */}
        <div className="p-4 border-t border-slate-100 space-y-2">
          {!speechSupported && (
            <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-1.5" data-testid="voice-unsupported-notice">
              Voice input is not supported in this browser (try Chrome or Edge). Text chat remains fully available.
            </p>
          )}

          {isListening && (
            <div className="flex items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-800" data-testid="voice-listening-status">
              <span className="font-semibold flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-rose-600 animate-pulse" />
                Listening... speak your question, then review &amp; send.
              </span>
              <button
                type="button"
                onClick={stopListening}
                className="rounded-lg bg-white border border-rose-200 px-2.5 py-0.5 font-bold text-rose-700 hover:bg-rose-100"
              >
                Stop
              </button>
            </div>
          )}

          {voiceError && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <AlertCircle size={14} className="mt-0.5 shrink-0" />
              <span>{voiceError}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              data-testid="chat-error"
              className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
            >
              <AlertCircle size={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="flex gap-2">
            <label htmlFor="chat-question-input" className="sr-only">
              Ask a sustainability question
            </label>
            <input
              id="chat-question-input"
              type="text"
              value={question}
              onChange={(e) => {
                setQuestion(e.target.value);
                if (error) setError('');
              }}
              placeholder="Ask or tap the mic to speak about electricity, water, fuel, or carbon factors..."
              className="flex-1 rounded-xl border border-slate-200 px-4 py-2.5 text-sm outline-none focus:border-green-500"
            />
            <button
              type="button"
              onClick={isListening ? stopListening : startListening}
              disabled={loading || !speechSupported}
              aria-label={isListening ? 'Stop voice recording' : 'Start voice input'}
              title={speechSupported ? 'Voice input (review before sending)' : 'Voice input not supported in this browser'}
              data-testid="chat-mic-btn"
              className={`inline-flex items-center justify-center rounded-xl border px-3.5 py-2.5 transition shrink-0 disabled:opacity-50 ${
                isListening
                  ? 'bg-rose-600 border-rose-600 text-white hover:bg-rose-700'
                  : 'bg-eco-50 border-eco-200 text-eco-800 hover:bg-eco-100'
              }`}
            >
              {isListening ? <MicOff size={17} /> : <Mic size={17} />}
            </button>
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-green-700 hover:bg-green-800 disabled:opacity-60 text-white px-5 py-2.5 text-sm font-semibold transition shrink-0"
            >
              <Send size={16} />
              Send
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}

export default ChatSection;
