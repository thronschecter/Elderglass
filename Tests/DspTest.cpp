// Offline checks for the pedal DSP (no JUCE, no host). Build target:
// ElderglassDspTest. Exits non-zero on the first failed check.

#include <chrono>
#include <cstdio>
#include <cmath>
#include <memory>
#include <vector>

#include "../Source/DSP/PedalCore.h"
#include "../Source/DSP/GranularModel.h"
#include "../Source/DSP/ReverseModel.h"
#include "../Source/DSP/Ducker.h"
#include "../Source/DSP/Ensemble.h"

namespace
{
    int failures = 0;

    void check(bool ok, const char* what)
    {
        std::printf("[%s] %s\n", ok ? " ok " : "FAIL", what);
        if (! ok)
            ++failures;
    }

    constexpr float sr = 48000.0f;

    // Guitar-ish test signal: decaying plucks plus a little noise.
    std::vector<float> makeInput(int seconds)
    {
        std::vector<float> x(static_cast<size_t>(sr * seconds), 0.0f);
        dsp::Random rng(42);
        for (size_t i = 0; i < x.size(); ++i)
        {
            const float t = static_cast<float>(i % static_cast<size_t>(sr)) / sr; // one pluck per second
            const float env = std::exp(-t * 4.0f);
            x[i] = 0.5f * env * (std::sin(dsp::twoPi * 196.0f * static_cast<float>(i) / sr)
                                 + 0.3f * std::sin(dsp::twoPi * 392.0f * static_cast<float>(i) / sr))
                 + 0.01f * rng.nextBipolar();
        }
        return x;
    }

    void testResamplerTransparent()
    {
        ClockedResampler r;
        r.reset();
        dsp::Random rng(1);
        std::vector<float> in(4000), out(4000);
        for (auto& v : in)
            v = rng.nextBipolar();
        for (size_t i = 0; i < in.size(); ++i)
            out[i] = r.process({ in[i], in[i] }, 1.0, [](StereoSample s) { return s; }).l;

        float maxErr = 0.0f;
        for (size_t i = ClockedResampler::latencySamples; i < in.size(); ++i)
            maxErr = std::max(maxErr, std::abs(out[i] - in[i - ClockedResampler::latencySamples]));
        check(maxErr < 1.0e-5f, "resampler at clock 1.0 is transparent with fixed latency");
    }

    void testResamplerWarpBounded()
    {
        for (double ratio : { 0.5, 0.7, 1.5, 2.0 })
        {
            ClockedResampler r;
            r.reset();
            float maxErr = 0.0f;
            const int lat = ClockedResampler::latencySamples;
            std::vector<float> in(8000);
            for (size_t i = 0; i < in.size(); ++i)
                in[i] = std::sin(dsp::twoPi * 440.0f * static_cast<float>(i) / sr);
            for (size_t i = 0; i < in.size(); ++i)
            {
                // Identity engine: resampling in and out again must give the input back.
                const float y = r.process({ in[i], in[i] }, ratio, [](StereoSample s) { return s; }).l;
                if (i > 200)
                    maxErr = std::max(maxErr, std::abs(y - in[i - lat]));
            }
            char msg[96];
            std::snprintf(msg, sizeof msg, "resampler round trip at clock %.1f (max err %.4f)", ratio, maxErr);
            check(maxErr < 0.01f, msg);
        }
    }

    struct RenderStats
    {
        bool finite = true;
        float peak = 0.0f;
        double wetEnergy = 0.0;
    };

    RenderStats render(PedalCore& pedal, const std::vector<float>& in, PedalSettings s, int warpFrom = -1)
    {
        RenderStats st;
        pedal.setSettings(s);
        pedal.prepare(sr);
        for (size_t i = 0; i < in.size(); ++i)
        {
            if (warpFrom >= 0 && static_cast<int>(i) == warpFrom)
            {
                s.warpHeld = true;
                pedal.setSettings(s);
            }
            const auto out = pedal.process({ in[i], in[i] });
            const float y = out.l;
            if (! std::isfinite(y) || ! std::isfinite(out.r))
            {
                st.finite = false;
                break;
            }
            st.peak = std::max(st.peak, std::abs(y));
            st.wetEnergy += static_cast<double>(y) * y;
        }
        return st;
    }

    template <typename Model>
    void testPrograms(const char* name)
    {
        const auto in = makeInput(6);
        for (int program = 0; program < 5; ++program)
        {
            for (float fb : { 0.4f, 1.0f })
            {
                PedalCore pedal(std::make_unique<Model>());
                PedalSettings s;
                s.program = program;
                s.feedback = fb;
                s.regen = fb;
                s.mix = 1.0f;
                s.mod = 0.3f;
                s.x = 0.7f;

                const auto start = std::chrono::steady_clock::now();
                const auto st = render(pedal, in, s);
                const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();

                char msg[160];
                std::snprintf(msg, sizeof msg, "%s P%d fb/regen %3.0f%%: finite, peak %.2f, has wet  (CPU %.1f%% of one core)",
                              name, program + 1, fb * 100.0f, st.peak, 100.0 * seconds / (static_cast<double>(in.size()) / sr));
                check(st.finite && st.peak < 4.0f && st.wetEnergy > 1.0, msg);
            }
        }
    }

    // Stereo off: both outputs must be identical (the mono pedal).
    // Stereo on: the sides must differ (decorrelated) yet survive a mono sum.
    template <typename Model>
    void testStereo(const char* name)
    {
        const auto in = makeInput(6);
        for (int program = 0; program < 5; ++program)
        {
            for (float stereo : { 0.0f, 1.0f })
            {
                PedalCore pedal(std::make_unique<Model>());
                PedalSettings s;
                s.program = program;
                s.mix = 1.0f;
                s.mod = 0.3f;
                s.feedback = 0.5f;
                s.regen = 0.4f;
                s.stereo = stereo;
                pedal.setSettings(s);
                pedal.prepare(sr);

                double ll = 0.0, rr = 0.0, lr = 0.0;
                float maxDiff = 0.0f;
                for (size_t i = 0; i < in.size(); ++i)
                {
                    const auto y = pedal.process({ in[i], in[i] });
                    if (i < static_cast<size_t>(sr * 2))
                        continue;
                    ll += static_cast<double>(y.l) * y.l;
                    rr += static_cast<double>(y.r) * y.r;
                    lr += static_cast<double>(y.l) * y.r;
                    maxDiff = std::max(maxDiff, std::abs(y.l - y.r));
                }

                char msg[160];
                if (stereo == 0.0f)
                {
                    std::snprintf(msg, sizeof msg, "%s P%d stereo off: L == R", name, program + 1);
                    check(maxDiff == 0.0f, msg);
                }
                else
                {
                    const double correlation = lr / std::sqrt(ll * rr);
                    // Energy of the mono sum relative to two uncorrelated
                    // channels: 1 = fine, near 0 = cancels in mono.
                    const double monoSum = (ll + rr + 2.0 * lr) / (ll + rr);
                    std::snprintf(msg, sizeof msg, "%s P%d stereo on: correlation %.2f, mono sum %.2f",
                                  name, program + 1, correlation, monoSum);
                    check(correlation < 0.95 && monoSum > 0.8, msg);
                }
            }
        }
    }

    // Reverse program 2: the windows play one after the other, each starts at
    // the newest sample and runs backwards.
    void testSplicedReverse()
    {
        constexpr int window = 4800, splice = 480;
        DelayStage stage;
        stage.setMode(DelayStage::Mode::Reverse);
        stage.setSpliceSamples(static_cast<float>(splice));
        stage.setTimeSamples(static_cast<float>(window));
        stage.prepare(sr, 1.0f);

        float maxErr = 0.0f, maxStep = 0.0f, last = 0.0f;
        for (int n = 0; n < 10 * window; ++n)
        {
            // A ramp makes the output tell which input sample it is playing.
            const float y = stage.process(static_cast<float>(n) / window);
            const int age = n % window;
            if (n >= 3 * window)
            {
                if (age >= splice)
                    maxErr = std::max(maxErr, std::abs(y - static_cast<float>(n - 2 * age - 1) / window));
                maxStep = std::max(maxStep, std::abs(y - last));
            }
            last = y;
        }
        char msg[128];
        std::snprintf(msg, sizeof msg, "spliced reverse plays each window backwards from now (err %.4f, max step %.4f)", maxErr, maxStep);
        check(maxErr < 2.0e-3f && maxStep < 0.02f, msg);
    }

    // The old model of reverse program 2 stays available: it must be its own
    // sound, and switching back and forth must leave nothing behind.
    void testOldOctaveUp()
    {
        const auto in = makeInput(4);
        const auto run = [&](int program, bool detour) {
            ReverseModel model;
            model.prepare(sr);
            ModelControls c;
            if (detour)
            {
                model.setProgram(program == 1 ? ReverseChannel::oldOctaveUpProgram : 1);
                model.reset();
                model.setControls(c);
                for (float x : in)
                    model.tick({ x, x });
            }
            model.setProgram(program);
            model.setControls(c);
            model.reset();
            double energy = 0.0;
            for (float x : in)
            {
                const float y = model.tick({ x, x }).l;
                energy += static_cast<double>(y) * y;
            }
            return energy;
        };
        const double now = run(1, false), old = run(ReverseChannel::oldOctaveUpProgram, false);
        const double nowAgain = run(1, true), oldAgain = run(ReverseChannel::oldOctaveUpProgram, true);
        char msg[160];
        std::snprintf(msg, sizeof msg, "reverse P2 old/new model: energy %.1f / %.1f, after switching %.1f / %.1f", old, now, oldAgain, nowAgain);
        // The reverb's modulation runs on through a reset, hence the tolerance.
        check(now > 1.0 && old > 1.0 && std::abs(now - old) > 0.02 * old
              && std::abs(nowAgain / now - 1.0) < 0.2 && std::abs(oldAgain / old - 1.0) < 0.2, msg);
    }

    void testDiveRise()
    {
        const auto in = makeInput(4);
        for (bool rise : { false, true })
        {
            PedalCore pedal(std::make_unique<GranularModel>());
            PedalSettings s;
            s.program = 1;
            s.mix = 1.0f;
            s.warpRise = rise;
            const auto st = render(pedal, in, s, static_cast<int>(sr));
            check(st.finite && st.peak < 4.0f, rise ? "rise held: finite and bounded" : "dive held: finite and bounded");
        }
    }

    void testDryPathAligned()
    {
        // Mix fully dry: output must be the input delayed by the pedal latency.
        const auto in = makeInput(1);
        PedalCore pedal(std::make_unique<GranularModel>());
        PedalSettings s;
        s.mix = 0.0f;
        pedal.setSettings(s);
        pedal.prepare(sr);

        float maxErr = 0.0f;
        for (size_t i = 0; i < in.size(); ++i)
        {
            const float y = pedal.process({ in[i], in[i] }).l;
            if (i >= PedalCore::latencySamples)
                maxErr = std::max(maxErr, std::abs(y - in[i - PedalCore::latencySamples]));
        }
        check(maxErr < 1.0e-5f, "mix 0%: dry passes unchanged with fixed latency");
    }

    void testBypassNoTrailsSilencesWet()
    {
        const auto in = makeInput(3);
        PedalCore pedal(std::make_unique<GranularModel>());
        PedalSettings s;
        s.mix = 1.0f;
        s.feedback = 0.9f;
        s.trails = false;
        pedal.setSettings(s);
        pedal.prepare(sr);

        for (size_t i = 0; i < in.size() / 2; ++i)
            pedal.process({ in[i], in[i] });

        s.enabled = false;
        pedal.setSettings(s);
        float maxErr = 0.0f;
        for (size_t i = in.size() / 2; i < in.size(); ++i)
        {
            const float y = pedal.process({ in[i], in[i] }).l;
            if (i > in.size() / 2 + static_cast<size_t>(sr * 0.05f))
                maxErr = std::max(maxErr, std::abs(y - in[i - PedalCore::latencySamples]));
        }
        check(maxErr < 1.0e-5f, "bypass without trails: only dry after the fade");
    }

    // Freeze: the pad must sustain after the input stops and the live
    // effect has decayed, stay bounded, and release back to the live sound.
    template <typename Model>
    void testFreezeSustains(const char* name)
    {
        const auto in = makeInput(3);
        for (int program = 0; program < 5; ++program)
        {
            PedalCore pedal(std::make_unique<Model>());
            PedalSettings s;
            s.program = program;
            s.mix = 1.0f;
            s.feedback = 0.3f;
            s.regen = 0.2f;
            pedal.setSettings(s);
            pedal.prepare(sr);

            bool finite = true;
            float peak = 0.0f;
            for (float x : in)
                pedal.process({ x, x });

            s.frozen = true;
            pedal.setSettings(s);
            double padEnergy = 0.0;
            const int silence = static_cast<int>(sr * 8.0f);
            for (int i = 0; i < silence; ++i)
            {
                const auto y = pedal.process({});
                finite = finite && std::isfinite(y.l) && std::isfinite(y.r);
                peak = std::max(peak, std::abs(y.l));
                if (i > silence - static_cast<int>(sr * 2.0f))
                    padEnergy += static_cast<double>(y.l) * y.l;
            }
            const double padRms = std::sqrt(padEnergy / (sr * 2.0));

            // Release: no gap (no 50 ms window of the first second drops
            // below -22 dB of the pad; a cut would), then a natural decay
            // (quiet after 12 s).
            s.frozen = false;
            pedal.setSettings(s);
            const int window = static_cast<int>(sr * 0.05f);
            double windowEnergy = 0.0, minWindowRms = 1.0e9, tailEnergy = 0.0;
            const int releaseSamples = static_cast<int>(sr * 14.0f);
            for (int i = 0; i < releaseSamples; ++i)
            {
                const auto y = pedal.process({});
                finite = finite && std::isfinite(y.l);
                peak = std::max(peak, std::abs(y.l));
                if (i < static_cast<int>(sr))
                {
                    windowEnergy += static_cast<double>(y.l) * y.l;
                    if ((i + 1) % window == 0)
                    {
                        minWindowRms = std::min(minWindowRms, std::sqrt(windowEnergy / window));
                        windowEnergy = 0.0;
                    }
                }
                if (i > releaseSamples - static_cast<int>(sr * 2.0f))
                    tailEnergy += static_cast<double>(y.l) * y.l;
            }
            const double tailRms = std::sqrt(tailEnergy / (sr * 2.0));

            char msg[200];
            std::snprintf(msg, sizeof msg, "%s P%d freeze: pad rms %.3f, peak %.2f, release: no gap (min %.3f), tail after 12 s %.5f",
                          name, program + 1, padRms, peak, minWindowRms, tailRms);
            check(finite && padRms > 0.01 && peak < 4.0f && minWindowRms > 0.08 * padRms && tailRms < 0.05 * padRms, msg);
        }
    }

    // Mono pedal: frozen outputs stay identical; freezing an empty pedal
    // (just prepared) is silent and safe.
    void testFreezeMonoAndEmpty()
    {
        const auto in = makeInput(2);
        PedalCore pedal(std::make_unique<GranularModel>());
        PedalSettings s;
        s.mix = 1.0f;
        pedal.setSettings(s);
        pedal.prepare(sr);
        for (float x : in)
            pedal.process({ x, x });
        s.frozen = true;
        pedal.setSettings(s);
        float maxDiff = 0.0f;
        for (int i = 0; i < static_cast<int>(sr * 2.0f); ++i)
        {
            const auto y = pedal.process({});
            maxDiff = std::max(maxDiff, std::abs(y.l - y.r));
        }
        check(maxDiff == 0.0f, "freeze, stereo off: outputs identical");

        PedalCore empty(std::make_unique<ReverseModel>());
        empty.setSettings(s);
        empty.prepare(sr);
        bool finite = true;
        float peak = 0.0f;
        for (int i = 0; i < static_cast<int>(sr * 1.0f); ++i)
        {
            const auto y = empty.process({});
            finite = finite && std::isfinite(y.l);
            peak = std::max(peak, std::abs(y.l));
        }
        check(finite && peak < 1.0e-6f, "freeze right after prepare: silent and finite");
    }

    // Both pedals in series, like the processor. Freeze, the freeze target,
    // programs, bypass, trails and stereo change at random block boundaries
    // (also in the middle of every fade). Nothing may blow up or click.
    void testFreezeToggleStress()
    {
        const auto in = makeInput(30);
        auto run = [&](bool chaos, float& maxStep)
        {
            PedalCore reverse(std::make_unique<ReverseModel>());
            PedalCore granular(std::make_unique<GranularModel>());
            PedalSettings rs, gs;
            rs.mix = gs.mix = 0.7f;
            reverse.setSettings(rs);
            granular.setSettings(gs);
            reverse.prepare(sr);
            granular.prepare(sr);

            dsp::Random rng(7);
            bool freeze = false, finite = true;
            int target = 1; // 0 granular, 1 both, 2 reverse (FreezeTarget)
            float last = 0.0f, peak = 0.0f;
            maxStep = 0.0f;
            size_t i = 0;
            while (i < in.size())
            {
                const size_t block = 16 + rng.nextInt() % 500;
                if (chaos)
                {
                    const float r = rng.nextFloat();
                    if (r < 0.25f)      freeze = ! freeze;
                    else if (r < 0.5f)  target = static_cast<int>(rng.nextInt() % 3);
                    else if (r < 0.53f) rs.program = static_cast<int>(rng.nextInt() % 5);
                    else if (r < 0.56f) gs.program = static_cast<int>(rng.nextInt() % 5);
                    else if (r < 0.58f) rs.enabled = ! rs.enabled;
                    else if (r < 0.60f) gs.trails = ! gs.trails;
                    else if (r < 0.62f) rs.stereo = gs.stereo = rng.nextFloat() < 0.5f ? 0.0f : 1.0f;
                }
                rs.frozen = freeze && target != 0;
                gs.frozen = freeze && target != 2;
                reverse.setSettings(rs);
                granular.setSettings(gs);

                for (size_t n = 0; n < block && i < in.size(); ++n, ++i)
                {
                    const auto y = granular.process(reverse.process({ in[i], in[i] }));
                    if (! std::isfinite(y.l) || ! std::isfinite(y.r))
                        finite = false;
                    peak = std::max(peak, std::abs(y.l));
                    if (i > 0)
                        maxStep = std::max(maxStep, std::abs(y.l - last));
                    last = y.l;
                }
            }
            return finite && peak < 4.0f;
        };

        float baselineStep = 0.0f, chaosStep = 0.0f;
        const bool baselineOk = run(false, baselineStep);
        const bool chaosOk = run(true, chaosStep);
        char msg[160];
        std::snprintf(msg, sizeof msg, "freeze/target toggled at random while frozen: finite, bounded, max step %.3f (steady %.3f)",
                      chaosStep, baselineStep);
        check(baselineOk && chaosOk && chaosStep < 1.5f * baselineStep + 0.05f, msg);
    }

    // Amplitude of the sine at `hz` in x[from, to), Hann-windowed.
    float toneLevel(const std::vector<float>& x, size_t from, size_t to, float hz)
    {
        double re = 0.0, im = 0.0, sum = 0.0;
        for (size_t i = from; i < to; ++i)
        {
            const double w = 0.5 - 0.5 * std::cos(6.283185307179586 * static_cast<double>(i - from) / static_cast<double>(to - from));
            const double phase = 6.283185307179586 * hz * static_cast<double>(i) / sr;
            re += w * x[i] * std::cos(phase);
            im += w * x[i] * std::sin(phase);
            sum += w;
        }
        return static_cast<float>(2.0 * std::sqrt(re * re + im * im) / sum);
    }

    void testEnsemble()
    {
        auto run = [](const std::vector<float>& in, float amount)
        {
            Ensemble e;
            e.prepare(sr);
            std::vector<float> out(in.size());
            for (size_t i = 0; i < in.size(); ++i)
                out[i] = e.process({ in[i], in[i] }, amount, false).l;
            return out;
        };

        auto tones = [](std::vector<float> hz, float amplitude)
        {
            std::vector<float> x(static_cast<size_t>(sr * 2.0f), 0.0f);
            for (float f : hz)
                for (size_t i = 0; i < x.size(); ++i)
                    x[i] += amplitude * static_cast<float>(std::sin(6.283185307179586 * std::fmod(static_cast<double>(f) * static_cast<double>(i) / sr, 1.0)));
            return x;
        };
        const size_t from = static_cast<size_t>(sr), to = static_cast<size_t>(2.0f * sr);
        auto note = [](int midi) { return 440.0f * std::pow(2.0f, (static_cast<float>(midi) - 69.0f) / 12.0f); };
        auto energy = [&](const std::vector<float>& x)
        {
            double sum = 0.0;
            for (size_t i = from; i < to; ++i)
                sum += static_cast<double>(x[i]) * x[i];
            return sum / static_cast<double>(to - from);
        };
        // Share of the sound (dB) that belongs to none of the given notes.
        auto residue = [&](const std::vector<float>& x, const std::vector<float>& hz)
        {
            std::vector<double> rest(x.begin() + static_cast<long>(from), x.begin() + static_cast<long>(to));
            const double n = static_cast<double>(rest.size());
            double total = 0.0, left = 0.0;
            for (size_t i = 0; i < rest.size(); ++i)
            {
                rest[i] *= 0.5 - 0.5 * std::cos(6.283185307179586 * static_cast<double>(i) / n);
                total += rest[i] * rest[i];
            }
            // Remove the 1 Hz bins around every partial (one second = 1 Hz).
            for (float f : hz)
                for (int p = 1; static_cast<float>(p) * f < 8000.0f; ++p)
                {
                    const int bin = static_cast<int>(std::lround(static_cast<float>(p) * f));
                    const int reach = 3 + static_cast<int>(0.004f * static_cast<float>(bin)); // detuned neighbours
                    for (int k = bin - reach; k <= bin + reach; ++k)
                    {
                        const double w = 6.283185307179586 * k / n;
                        const double c1 = std::cos(w), s1 = std::sin(w);
                        double c = 1.0, s = 0.0, re = 0.0, im = 0.0;
                        for (double v : rest)
                        {
                            re += v * c; im += v * s;
                            const double t = c * c1 - s * s1; s = s * c1 + c * s1; c = t;
                        }
                        c = 1.0; s = 0.0;
                        for (double& v : rest)
                        {
                            v -= 2.0 / n * (re * c + im * s);
                            const double t = c * c1 - s * s1; s = s * c1 + c * s1; c = t;
                        }
                    }
                }
            // What lies above 8 kHz is not checked.
            dsp::OnePole lp1, lp2, lp3;
            for (auto* f : { &lp1, &lp2, &lp3 })
                f->setCutoff(4000.0f, sr);
            for (double v : rest)
            {
                const float y = lp3.process(lp2.process(lp1.process(static_cast<float>(v))));
                left += static_cast<double>(y) * y;
            }
            return static_cast<float>(10.0 * std::log10(left / total + 1.0e-12));
        };

        // The level is the measured one, across the whole range.
        double sumDb = 0.0;
        int count = 0;
        for (int midi = 43; midi <= 86; midi += 3)
        {
            const auto out = run(tones({ note(midi) }, 0.001f), 1.0f);
            for (int p = 2; static_cast<float>(p) * note(midi) < 1600.0f && p <= 6; ++p, ++count) // below the low-pass
                sumDb += 20.0 * std::log10(toneLevel(out, from, to, static_cast<float>(p) * note(midi)) * static_cast<float>(p) / 0.001f);
        }
        const float meanDb = static_cast<float>(sumDb / count);
        char msg[160];
        std::snprintf(msg, sizeof msg, "ensemble: sawtooth partials, %.1f dB/n above a quiet note", meanDb);
        check(std::abs(meanDb - 3.9f) < 1.5f, msg);

        // Notes sounding together must not distort each other.
        for (int semitones : { 0, 3, 4, 7 })
        {
            const std::vector<float> hz { note(57), note(57 + semitones) };
            const float r = residue(run(tones(hz, 0.05f), 1.0f), hz);
            std::snprintf(msg, sizeof msg, "ensemble: two notes %d semitones apart stay clean (rest %.0f dB)", semitones, r);
            check(r < -15.0f, msg);
        }

        // Nothing for input outside the bands; loud notes are compressed.
        const double inside = energy(run(tones({ 220.0f }, 0.1f), 1.0f));
        check(energy(run(tones({ 50.0f }, 0.1f), 1.0f)) < 0.001 * inside
                  && energy(run(tones({ 3000.0f }, 0.1f), 1.0f)) < 0.001 * inside,
              "ensemble: silent for notes outside F2 to E6");
        const double ratio = 10.0 * std::log10(energy(run(tones({ 220.0f }, 0.5f), 1.0f)) / energy(run(tones({ 220.0f }, 0.25f), 1.0f)));
        std::snprintf(msg, sizeof msg, "ensemble: 6 dB more input gives %.1f dB more pad at high level", ratio);
        check(ratio > 0.0 && ratio < 3.0, msg);

        const auto in = makeInput(4);
        bool silent = true;
        for (float y : run(in, 0.0f))
            silent = silent && y == 0.0f;
        check(silent, "ensemble: 0% adds exactly nothing");

        // Attack: the pad swells in more slowly, not more quietly in the end.
        auto halfway = [&](float attackMs, double& end)
        {
            Ensemble e;
            e.setAttackMs(attackMs);
            e.prepare(sr);
            std::vector<double> p;
            const auto x = tones({ 220.0f }, 0.25f);
            for (size_t w = 0; w + 480 <= x.size(); w += 480)
            {
                double s = 0.0;
                for (size_t i = w; i < w + 480; ++i)
                {
                    const float y = e.process({ x[i], x[i] }, 1.0f, false).l;
                    s += y * y;
                }
                p.push_back(s);
            }
            end = p.back();
            size_t k = 0;
            while (p[k] < 0.25 * end) ++k; // half the amplitude
            return 10.0 * static_cast<double>(k);
        };
        double endFast = 0.0, endPedal = 0.0;
        const double fast = halfway(0.0f, endFast), pedal = halfway(EnsembleTuning::pedalAttackMs, endPedal);
        std::snprintf(msg, sizeof msg, "ensemble: attack 0 / 70 ms reaches half the level after %.0f / %.0f ms", fast, pedal);
        check(fast < 50.0 && pedal > 60.0 && pedal < 130.0 && std::abs(10.0 * std::log10(endPedal / endFast)) < 0.5, msg);

        // Cost, stereo channel independence, and dying away after the input.
        Ensemble e;
        e.prepare(sr);
        const auto start = std::chrono::steady_clock::now();
        bool finite = true, rightSilent = true;
        for (float x : in)
        {
            const auto y = e.process({ x, 0.0f }, 1.0f, true);
            finite = finite && std::isfinite(y.l) && std::isfinite(y.r);
            rightSilent = rightSilent && std::abs(y.r) < 1.0e-6f;
        }
        const double cpu = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count() / 4.0;
        std::snprintf(msg, sizeof msg, "ensemble: stereo sides are independent and finite (CPU %.1f%% of one core)", 100.0 * cpu);
        check(finite && rightSilent, msg);
        float tail = 0.0f;
        for (int i = 0; i < static_cast<int>(sr * 4.0f); ++i)
        {
            const float y = e.process({}, 1.0f, true).l;
            finite = finite && std::isfinite(y);
            if (i > static_cast<int>(sr * 3.9f))
                tail = std::max(tail, std::abs(y));
        }
        check(finite && tail < 1.0e-5f, "ensemble: dies away after the input stops");

        // The pad enters the wet path only.
        PedalCore dry(std::make_unique<ReverseModel>()), wet(std::make_unique<ReverseModel>());
        PedalSettings s;
        s.mix = 0.0f;
        dry.setSettings(s);
        dry.prepare(sr);
        s.mix = 1.0f;
        wet.setSettings(s);
        wet.prepare(sr);
        float dryOut = 0.0f, wetOut = 0.0f;
        for (float x : in)
        {
            dryOut = std::max(dryOut, std::abs(dry.process({}, 1.0f, { x, x }).l));
            wetOut = std::max(wetOut, std::abs(wet.process({}, 1.0f, { x, x }).l));
        }
        check(dryOut < 1.0e-5f && wetOut > 0.05f, "ensemble: reaches the wet path, never the dry path");

        // The original steps back in the wet path only: none at 0 %, -12 dB at 100 %.
        auto originalLevel = [&](float mix, float amount)
        {
            PedalCore full(std::make_unique<ReverseModel>()), lowered(std::make_unique<ReverseModel>());
            PedalSettings p;
            p.mix = mix;
            p.feedback = 0.0f;
            p.mod = 0.0f;
            double a = 0.0, b = 0.0;
            for (auto* core : { &full, &lowered })
            {
                core->setSettings(p);
                core->prepare(sr);
            }
            for (float x : in)
            {
                const float u = full.process({ x, x }).l;
                const float v = lowered.process({ x, x }, 1.0f, {}, EnsembleTuning::originalGain(amount)).l;
                a += u * u;
                b += v * v;
            }
            return 10.0 * std::log10(b / a);
        };
        const double wetFull = originalLevel(1.0f, 1.0f), wetHalf = originalLevel(1.0f, 0.5f);
        std::snprintf(msg, sizeof msg, "ensemble: original in the wet path %.1f dB at 50%%, %.1f dB at 100%%", wetHalf, wetFull);
        check(std::abs(wetFull + 12.0) < 0.7 && std::abs(wetHalf + 6.0) < 0.7, msg);
        check(originalLevel(1.0f, 0.0f) == 0.0 && std::abs(originalLevel(0.0f, 1.0f)) < 1.0e-6,
              "ensemble: original unchanged at 0% and in the dry path");

        // Section: 0 is exactly the pedal, 1 a string section at the same
        // level, stereo in series and still independent sides in parallel.
        {
            const auto chord = tones({ 196.0f, 233.08f, 293.66f, 392.0f }, 0.05f);
            auto play = [&](float section, bool separate, float rightInput)
            {
                Ensemble e;
                e.prepare(sr);
                e.setSection(section);
                std::vector<StereoSample> out(chord.size());
                for (size_t i = 0; i < chord.size(); ++i)
                    out[i] = e.process({ chord[i], rightInput * chord[i] }, 1.0f, separate);
                return out;
            };
            auto power = [&](const std::vector<StereoSample>& x)
            {
                double sum = 0.0;
                for (size_t i = from; i < to; ++i)
                    sum += 0.5 * (static_cast<double>(x[i].l) * x[i].l + static_cast<double>(x[i].r) * x[i].r);
                return sum;
            };
            const auto pedal = play(0.0f, false, 1.0f);
            const auto plain = run(chord, 1.0f);
            bool same = true;
            for (size_t i = 0; i < pedal.size(); ++i)
                same = same && pedal[i].l == plain[i] && pedal[i].r == plain[i];
            check(same, "ensemble: section 0% is exactly the pedal");

            const auto start = std::chrono::steady_clock::now();
            const auto full = play(1.0f, false, 1.0f);
            const double cpu = 100.0 * std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count() / 2.0;
            double l2 = 0.0, r2 = 0.0, lr = 0.0;
            bool finite = true;
            for (size_t i = from; i < to; ++i)
            {
                finite = finite && std::isfinite(full[i].l) && std::isfinite(full[i].r);
                l2 += static_cast<double>(full[i].l) * full[i].l;
                r2 += static_cast<double>(full[i].r) * full[i].r;
                lr += static_cast<double>(full[i].l) * full[i].r;
            }
            const double level = 10.0 * std::log10(power(full) / power(pedal)), corr = lr / std::sqrt(l2 * r2);
            std::snprintf(msg, sizeof msg, "ensemble: section 100%% level %.2f dB against the pedal, sides correlate %.2f (CPU %.1f%%)", level, corr, cpu);
            check(finite && std::abs(level) < 1.0 && corr > 0.2 && corr < 0.85, msg);

            const auto parallel = play(1.0f, true, 0.0f);
            double leftPower = 0.0, rightMax = 0.0;
            for (size_t i = from; i < to; ++i)
            {
                leftPower += static_cast<double>(parallel[i].l) * parallel[i].l;
                rightMax = std::max(rightMax, static_cast<double>(std::abs(parallel[i].r)));
            }
            const double parallelLevel = 10.0 * std::log10(leftPower / power(pedal));
            std::snprintf(msg, sizeof msg, "ensemble: section 100%% in parallel keeps the sides apart (level %.2f dB)", parallelLevel);
            check(rightMax < 1.0e-6 && std::abs(parallelLevel) < 1.0, msg);
        }
    }

    void testDucker()
    {
        auto run = [](float level, float sensitivity, float amount, float seconds)
        {
            Ducker d;
            d.prepare(sr);
            for (int i = 0; i < static_cast<int>(sr * seconds); ++i)
                d.process(level * std::sin(dsp::twoPi * 220.0f * static_cast<float>(i) / sr), sensitivity, amount);
            return d.getGain();
        };

        check(run(0.5f, 1.0f, 0.0f, 0.5f) == 1.0f, "ducker: amount 0 never ducks");
        check(run(0.5f, 1.0f, 1.0f, 0.5f) < 0.01f, "ducker: loud input, full amount mutes the wet");
        check(std::abs(run(0.5f, 1.0f, 0.5f, 0.5f) - 0.5f) < 0.01f, "ducker: amount 50% halves the wet");
        check(run(0.01f, 0.0f, 1.0f, 0.5f) > 0.99f, "ducker: quiet input at low sensitivity does not duck");
        check(run(0.01f, 1.0f, 1.0f, 0.5f) < 0.1f, "ducker: quiet input at high sensitivity ducks");

        // Recovery: duck, then silence; the wet comes back within a second or two.
        Ducker d;
        d.prepare(sr);
        for (int i = 0; i < static_cast<int>(sr * 0.3f); ++i)
            d.process(0.5f, 1.0f, 1.0f);
        const float ducked = d.getGain();
        for (int i = 0; i < static_cast<int>(sr * 1.5f); ++i)
            d.process(0.0f, 1.0f, 1.0f);
        check(ducked < 0.01f && d.getGain() > 0.95f, "ducker: wet recovers after the input stops");

        // Ducking reaches the wet path only: with mix 0 % the dry is unchanged.
        const auto in = makeInput(1);
        PedalCore pedal(std::make_unique<ReverseModel>());
        PedalSettings s;
        s.mix = 0.0f;
        pedal.setSettings(s);
        pedal.prepare(sr);
        float maxErr = 0.0f;
        for (size_t i = 0; i < in.size(); ++i)
        {
            const float y = pedal.process({ in[i], in[i] }, 0.0f).l;
            if (i >= PedalCore::latencySamples)
                maxErr = std::max(maxErr, std::abs(y - in[i - PedalCore::latencySamples]));
        }
        check(maxErr < 1.0e-5f, "ducking leaves the dry path untouched");
    }
}

// A reverb at its maximum size must sound the same as one with room to spare:
// the modulated reads have to fit into the delay lines.
static void testReverbFullSize()
{
    for (const float sampleRate : { 44100.0f, 48000.0f, 96000.0f })
    {
        FdnReverb tight, roomy;
        const float size = ReverseChannel::maxReverbSize;
        // Set before prepare(), so neither glides from another size.
        tight.setSize(size);
        roomy.setSize(size);
        tight.prepare(sampleRate, size, 0x51u);
        roomy.prepare(sampleRate, 2.0f * size, 0x51u);
        tight.setDecaySeconds(4.0f);
        roomy.setDecaySeconds(4.0f);

        float maxDiff = 0.0f;
        dsp::Random rng(7u);
        for (int n = 0; n < static_cast<int>(8.0f * sampleRate); ++n)
        {
            const float x = n < static_cast<int>(sampleRate) ? rng.nextFloat() - 0.5f : 0.0f;
            maxDiff = std::max(maxDiff, std::abs(tight.process(x) - roomy.process(x)));
        }
        char msg[96];
        std::snprintf(msg, sizeof msg, "reverb at full size has room for its modulation (%.0f Hz, max diff %g)", sampleRate, maxDiff);
        check(maxDiff == 0.0f, msg);
    }
}

int main()
{
    testReverbFullSize();
    testResamplerTransparent();
    testResamplerWarpBounded();
    testDryPathAligned();
    testBypassNoTrailsSilencesWet();
    testPrograms<GranularModel>("granular");
    testPrograms<ReverseModel>("reverse ");
    testStereo<GranularModel>("granular");
    testStereo<ReverseModel>("reverse ");
    testSplicedReverse();
    testOldOctaveUp();
    testDiveRise();
    testDucker();
    testEnsemble();
    testFreezeSustains<GranularModel>("granular");
    testFreezeSustains<ReverseModel>("reverse ");
    testFreezeMonoAndEmpty();
    testFreezeToggleStress();

    std::printf("\n%s (%d failure%s)\n", failures == 0 ? "ALL PASSED" : "FAILED", failures, failures == 1 ? "" : "s");
    return failures == 0 ? 0 : 1;
}
