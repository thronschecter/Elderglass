#pragma once

#include <juce_audio_processors/juce_audio_processors.h>

#include "Parameters.h"
#include "DSP/PedalCore.h"
#include "DSP/Ducker.h"
#include "DSP/Ensemble.h"
#include "Presets.h"
#include "MidiLearn.h"

//==============================================================================
// Elderglass: two pedals (reverse + granular) with three routings:
//   Reverse -> Granular, Granular -> Reverse
//             mono (like the hardware: mono sum in, same signal on both sides)
//             or stereo (`stereo` switch: true stereo in, the pedals' stereo
//             engines; see ReverseModel / GrainStage)
//   Parallel: each pedal sits in its own channel path; `swap` moves the
//             pedals between the left and right paths (not just the outputs).
// `width` is a mid/side control on the output: 0 % mono, 100 % as is, 200 %
// extra wide. A mono source's dry signal is all mid, so width only moves the
// effect.
// Ducking (`duck` amount, `duckSens` sensitivity) follows the plugin input
// and turns down both pedals' wet signals while you play; dry is untouched.
// Ensemble (`ensemble`) adds a string-machine pad (see Ensemble) to the wet
// input of the first pedal that is on, in parallel to both, and lowers
// the original signal there by up to 12 dB; dry is untouched. `ensembleAttack`
// sets how slowly the pad swells in, `ensembleSection` turns its sawtooths
// into a string section.
// Freeze (`freeze`, `freezeTarget`) holds the granular, the reverse or both
// pedals' wet sound as a pad (see FreezeStage).
// Latency is constant across routings (2 x the pedal latency), so switching
// routing never shifts the plugin in time.
// MIDI input is only read for CC control and MIDI learn (see MidiLearn).
//==============================================================================
class ElderglassAudioProcessor final : public juce::AudioProcessor
{
public:
    ElderglassAudioProcessor();
    ~ElderglassAudioProcessor() override = default;

    void prepareToPlay(double sampleRate, int samplesPerBlock) override;
    void releaseResources() override;
    bool isBusesLayoutSupported(const BusesLayout& layouts) const override;
    void processBlock(juce::AudioBuffer<float>&, juce::MidiBuffer&) override;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return JucePlugin_Name; }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 20.0; }

    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return {}; }
    void changeProgramName(int, const juce::String&) override {}

    void getStateInformation(juce::MemoryBlock& destData) override;
    void setStateInformation(const void* data, int sizeInBytes) override;

    // Message thread: tap tempo for the pedal with this parameter prefix.
    void tap(const juce::String& pedalPrefix, double pressAgeMs);

    MidiLearn& getMidiLearn() { return midiLearn; }

    // Message thread: factory presets for the UI's preset menu. The name of
    // the last loaded preset is kept in the saved state.
    juce::var getPresetList() const;
    juce::String loadPreset(int index);
    juce::String getPresetName() const;

    juce::AudioProcessorValueTreeState parameters;

private:
    static juce::AudioProcessorValueTreeState::ParameterLayout createParameterLayout();

    static constexpr int pedalLatency = PedalCore::latencySamples;
    static inline const juce::Identifier presetProperty { "preset" };

    PedalCore reversePedal, granularPedal;
    PedalParameterSet reverseParams, granularParams;
    TapTempo reverseTap, granularTap;
    // Declared after the parameter sets it points into.
    MidiLearn midiLearn;
    FactoryPresets factoryPresets;

    std::atomic<float>* routingParam = nullptr;
    std::atomic<float>* swapParam    = nullptr;
    std::atomic<float>* outputParam  = nullptr;
    std::atomic<float>* stereoParam  = nullptr;
    std::atomic<float>* widthParam   = nullptr;
    std::atomic<float>* duckParam     = nullptr;
    std::atomic<float>* duckSensParam = nullptr;
    std::atomic<float>* ensembleParam = nullptr;
    std::atomic<float>* ensembleAttackParam = nullptr;
    std::atomic<float>* ensembleSectionParam = nullptr;
    std::atomic<float>* freezeParam       = nullptr;
    std::atomic<float>* freezeTargetParam = nullptr;

    // Routing changes: fade out, switch, fade in.
    int activeRouting = 0;
    float routingGain = 1.0f, routingRamp = 0.001f;
    // Swap crossfade position: 0 = reverse left / granular right, 1 = swapped.
    float swapPosition = 0.0f, swapRamp = 0.001f;
    juce::SmoothedValue<float> outputGain, width, duckAmount, duckSensitivity, ensembleAmount, ensembleSection;
    Ensemble ensemble;
    Ducker ducker;
    // Series stereo blend of the inputs: 0 = mono sum to both, 1 = L/R.
    float stereoPosition = 0.0f, stereoRamp = 0.001f;

    // Extra delay so parallel mode matches the two-pedal latency of series mode.
    float parallelDelay[2][pedalLatency] {};
    int parallelDelayIndex = 0;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(ElderglassAudioProcessor)
};
