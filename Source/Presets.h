#pragma once

#include <juce_audio_processors/juce_audio_processors.h>

//==============================================================================
// Factory presets, read from Presets/Factory.json (embedded as binary data).
// A preset lists parameter values in their own units; every parameter it
// leaves out loads its default, except those in `isKept` (looks, freeze and
// held switches), which a preset never touches. Index -1 is "Init": all
// defaults. Message thread only.
//==============================================================================
class FactoryPresets
{
public:
    struct Preset
    {
        juce::String category, name;
        juce::NamedValueSet values; // parameter ID -> value in parameter units
    };

    FactoryPresets();

    const juce::Array<Preset>& all() const noexcept { return presets; }

    // Sets every parameter of `processor` as preset `index` (-1: Init) says,
    // each as one host gesture. Returns the preset's name.
    juce::String load(int index, juce::AudioProcessor& processor) const;

    // For the UI: { categories: [ { name, presets: [ { index, name } ] } ] }.
    juce::var toVar() const;

    static bool isKept(const juce::String& parameterId);

private:
    juce::Array<Preset> presets;
};
