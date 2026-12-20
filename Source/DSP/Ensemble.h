#pragma once

#include "DspUtils.h"

//==============================================================================
// Ensemble: a string-like pad made from upper partials of the input, modelled
// on the Ensemble switch of the Strymon Cloudburst. Known from Strymon: 48
// bands are analysed all the time, upper partials are generated from what each
// band holds, and the result goes into the reverb's input.
//
// Here each band is a complex band-pass. Multiplying a band's phase by n gives
// the n-th partial of whatever note is in it, so chords work without any
// pitch detection. A slow envelope per band turns plucks into a pad.
//
// PRELIMINARY: everything in EnsembleTuning is an estimate. It gets replaced
// by measured values, see Measurements/CloudburstEnsemble/PLAN.md.
//==============================================================================
struct EnsembleTuning
{
    static constexpr int numBands = 48; // published by Strymon
    static constexpr float lowestHz = 60.0f, highestHz = 2400.0f;
    static constexpr float bandwidth = 0.09f; // pole bandwidth relative to the centre

    // Level of partials 2..8 relative to the input note at 100 %.
    static constexpr int numPartials = 7;
    static constexpr float partialGain[numPartials] = { 0.50f, 0.35f, 0.28f, 0.18f, 0.14f, 0.10f, 0.08f };
    static constexpr float brightnessHz = 5000.0f; // partials above this get softer

    static constexpr float attackMs = 40.0f, releaseMs = 250.0f;

    // Knob 0..1 -> level of the pad.
    static float knobGain(float amount) noexcept { return amount * amount; }
};

class Ensemble
{
public:
    void prepare(float sampleRate)
    {
        constexpr float ratio = EnsembleTuning::highestHz / EnsembleTuning::lowestHz;
        for (int b = 0; b < numBands; ++b)
        {
            centre[b] = EnsembleTuning::lowestHz * std::pow(ratio, static_cast<float>(b) / (numBands - 1));
            const float radius = std::exp(-dsp::twoPi * EnsembleTuning::bandwidth * centre[b] / sampleRate);
            poleRe[b] = radius * std::cos(dsp::twoPi * centre[b] / sampleRate);
            poleIm[b] = radius * std::sin(dsp::twoPi * centre[b] / sampleRate);
            inputGain[b] = 1.0f - radius;
        }

        // The bands overlap: scale so that one steady note, summed over all
        // bands, comes out at its own level (the 2 is for the half of a real
        // signal's amplitude that sits at negative frequencies).
        const float middle = std::sqrt(EnsembleTuning::lowestHz * EnsembleTuning::highestHz);
        float sum = 0.0f;
        for (float fc : centre)
        {
            const float offset = (middle - fc) / (EnsembleTuning::bandwidth * fc);
            sum += std::pow(1.0f + offset * offset, -1.5f);
        }

        for (int p = 0; p < numPartials; ++p)
            for (int b = 0; b < numBands; ++b)
            {
                const float hz = static_cast<float>(p + 2) * centre[b];
                const float tilt = hz / EnsembleTuning::brightnessHz;
                // No partials near Nyquist: they would alias. The margin covers
                // notes above the band's centre.
                weight[p][b] = 1.3f * hz > 0.45f * sampleRate
                                   ? 0.0f
                                   : 2.0f / sum * EnsembleTuning::partialGain[p] / std::sqrt(1.0f + tilt * tilt);
            }

        attackCoeff  = coefficient(EnsembleTuning::attackMs, sampleRate);
        releaseCoeff = coefficient(EnsembleTuning::releaseMs, sampleRate);
        reset();
    }

    void reset() noexcept
    {
        left = {};
        right = {};
        rightRunning = false;
        idle = true;
    }

    // amount 0..1, already smoothed. At exactly 0 the output is exactly 0 and
    // nothing is computed. With `stereo` off only the left input is used and
    // both outputs are the same.
    StereoSample process(StereoSample in, float amount, bool stereo) noexcept
    {
        if (amount <= 0.0f)
        {
            if (! idle)
                reset();
            return {};
        }
        idle = false;

        if (stereo && ! rightRunning)
            right = left; // until now both sides were the same signal
        rightRunning = stereo;

        const float gain = EnsembleTuning::knobGain(amount);
        const float l = gain * tick(left, in.l);
        return { l, stereo ? gain * tick(right, in.r) : l };
    }

private:
    static constexpr int numBands = EnsembleTuning::numBands;
    static constexpr int numPartials = EnsembleTuning::numPartials;

    struct Channel
    {
        float re1[numBands] {}, im1[numBands] {};
        float re2[numBands] {}, im2[numBands] {};
        float re3[numBands] {}, im3[numBands] {};
        float envelope[numBands] {};
    };

    static float coefficient(float ms, float sampleRate) noexcept
    {
        return 1.0f - std::exp(-1.0f / (0.001f * ms * sampleRate));
    }

    // Plain loops over arrays, so the compiler can vectorise them.
    float tick(Channel& c, float x) noexcept
    {
        float unitRe[numBands], unitIm[numBands], out[numBands];

        for (int b = 0; b < numBands; ++b)
        {
            // Three equal complex one-pole stages.
            const float pr = poleRe[b], pi = poleIm[b], g = inputGain[b];
            const float r1 = pr * c.re1[b] - pi * c.im1[b] + g * x;
            const float i1 = pr * c.im1[b] + pi * c.re1[b];
            const float r2 = pr * c.re2[b] - pi * c.im2[b] + g * r1;
            const float i2 = pr * c.im2[b] + pi * c.re2[b] + g * i1;
            const float r3 = pr * c.re3[b] - pi * c.im3[b] + g * r2;
            const float i3 = pr * c.im3[b] + pi * c.re3[b] + g * i2;
            c.re1[b] = r1; c.im1[b] = i1;
            c.re2[b] = r2; c.im2[b] = i2;
            c.re3[b] = r3; c.im3[b] = i3;

            // Neighbouring bands hear the same note with different phase
            // shifts. Multiplied by n these would cancel the partials at some
            // pitches. The shift of one stage is the angle between stage 3 and
            // stage 2, so turning back by three times that angle leaves the
            // phase of the input, equal in all bands.
            const float sr = r3 * r2 + i3 * i2;
            const float si = r3 * i2 - i3 * r2; // conjugate: turns back
            const float sn = 1.0f / std::sqrt(sr * sr + si * si + 1.0e-24f);
            const float tr = sr * sn, ti = si * sn;
            const float t2r = tr * tr - ti * ti, t2i = 2.0f * tr * ti;
            const float t3r = t2r * tr - t2i * ti, t3i = t2r * ti + t2i * tr;

            const float level = std::sqrt(r3 * r3 + i3 * i3 + 1.0e-24f);
            const float un = 1.0f / level;
            unitRe[b] = (r3 * t3r - i3 * t3i) * un;
            unitIm[b] = (r3 * t3i + i3 * t3r) * un;

            const float diff = level - c.envelope[b];
            c.envelope[b] += (diff > 0.0f ? attackCoeff : releaseCoeff) * diff;
            out[b] = 0.0f;
        }

        float powRe[numBands], powIm[numBands];
        std::copy(std::begin(unitRe), std::end(unitRe), std::begin(powRe));
        std::copy(std::begin(unitIm), std::end(unitIm), std::begin(powIm));
        for (const auto& w : weight)
            for (int b = 0; b < numBands; ++b)
            {
                const float re = powRe[b] * unitRe[b] - powIm[b] * unitIm[b];
                powIm[b] = powRe[b] * unitIm[b] + powIm[b] * unitRe[b];
                powRe[b] = re;
                out[b] += w[b] * re;
            }

        float y = 0.0f;
        for (int b = 0; b < numBands; ++b)
            y += c.envelope[b] * out[b];
        return y;
    }

    float centre[numBands] {};
    float poleRe[numBands] {}, poleIm[numBands] {}, inputGain[numBands] {};
    float weight[numPartials][numBands] {};
    float attackCoeff = 1.0f, releaseCoeff = 1.0f;

    Channel left, right;
    bool rightRunning = false;
    bool idle = true;
};
