#include "Presets.h"
#include "Parameters.h"
#include "BinaryData.h"

FactoryPresets::FactoryPresets()
{
    int size = 0;
    const auto* data = BinaryData::getNamedResource("Factory_json", size);
    jassert(data != nullptr);
    if (data == nullptr)
        return;

    const auto json = juce::JSON::parse(juce::String::fromUTF8(data, size));
    for (const auto& category : *json["categories"].getArray())
        for (const auto& preset : *category["presets"].getArray())
        {
            Preset p { category["name"].toString(), preset["name"].toString(), {} };
            if (auto* values = preset["values"].getDynamicObject())
                p.values = values->getProperties();
            presets.add(std::move(p));
        }
}

bool FactoryPresets::isKept(const juce::String& id)
{
    return id == IDs::faceplate.getParamID() || id == IDs::freezeLook.getParamID()
        || id == IDs::freeze.getParamID() || id.endsWith(IDs::warp);
}

juce::String FactoryPresets::load(int index, juce::AudioProcessor& processor) const
{
    const auto* preset = juce::isPositiveAndBelow(index, presets.size()) ? &presets.getReference(index) : nullptr;

    for (auto* parameter : processor.getParameters())
    {
        auto* ranged = dynamic_cast<juce::RangedAudioParameter*>(parameter);
        if (ranged == nullptr || isKept(ranged->getParameterID()))
            continue;

        float normalised = ranged->getDefaultValue();
        if (preset != nullptr)
            if (const auto* value = preset->values.getVarPointer(ranged->getParameterID()))
                normalised = ranged->convertTo0to1(static_cast<float>(static_cast<double>(*value)));

        if (normalised != ranged->getValue())
        {
            ranged->beginChangeGesture();
            ranged->setValueNotifyingHost(normalised);
            ranged->endChangeGesture();
        }
    }
    return preset != nullptr ? preset->name : juce::String("Init");
}

juce::var FactoryPresets::toVar() const
{
    juce::Array<juce::var> categories;
    juce::DynamicObject* current = nullptr;
    juce::String currentName;
    for (int i = 0; i < presets.size(); ++i)
    {
        const auto& p = presets.getReference(i);
        if (current == nullptr || p.category != currentName)
        {
            current = new juce::DynamicObject();
            current->setProperty("name", p.category);
            current->setProperty("presets", juce::Array<juce::var>());
            categories.add(juce::var(current));
            currentName = p.category;
        }
        auto* entry = new juce::DynamicObject();
        entry->setProperty("index", i);
        entry->setProperty("name", p.name);
        current->getProperty("presets").getArray()->add(juce::var(entry));
    }
    auto* result = new juce::DynamicObject();
    result->setProperty("categories", categories);
    return juce::var(result);
}
