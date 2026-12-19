// Schickt stimulus.f32 mit den Reglerstellungen aus takes.csv durch unser
// Modell und schreibt NN.wav (Kanal 1 = Modell, Kanal 2 = Testsignal), also
// dasselbe Format wie die Aufnahmen vom Pedal.
//
//   render_model <stimulus.f32> <takes.csv> <zielordner>

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "../../Source/DSP/PedalCore.h"
#include "../../Source/DSP/ReverseModel.h"

namespace
{
    constexpr float sr = 48000.0f;

    struct Take
    {
        std::string id;
        PedalSettings settings;
        bool cable = false;
    };

    std::vector<Take> readTakes(const char* path)
    {
        std::ifstream file(path);
        std::vector<Take> takes;
        std::string line;
        std::getline(file, line); // Kopfzeile
        while (std::getline(file, line))
        {
            std::stringstream ss(line);
            std::vector<std::string> c;
            for (std::string cell; std::getline(ss, cell, ',');)
                c.push_back(cell);
            if (c.size() < 8)
                continue;
            const auto pct = [&](size_t i) { return std::stof(c[i]) / 100.0f; };
            Take t;
            t.id = c[0];
            t.cable = c[1] == "cable";
            auto& s = t.settings;
            s.program = 1;
            s.mod = 0.0f;
            s.feedback = pct(2);
            s.regen = pct(3);
            s.x = pct(4);
            s.tone = pct(5);
            s.timeNorm = pct(6);
            s.timeMs = ReverseChannel::octaveUpTimeMs(s.timeNorm); // wie Source/Parameters.cpp
            s.mix = pct(7);
            takes.push_back(t);
        }
        return takes;
    }

    bool writeWav(const std::filesystem::path& path, const std::vector<float>& interleaved)
    {
        std::ofstream f(path, std::ios::binary);
        const auto u32 = [&](uint32_t v) { f.write(reinterpret_cast<const char*>(&v), 4); };
        const auto u16 = [&](uint16_t v) { f.write(reinterpret_cast<const char*>(&v), 2); };
        const auto bytes = static_cast<uint32_t>(interleaved.size() * 4);
        f.write("RIFF", 4); u32(36 + bytes); f.write("WAVEfmt ", 8);
        u32(16); u16(3); u16(2); u32(48000); u32(48000 * 8); u16(8); u16(32); // float, stereo
        f.write("data", 4); u32(bytes);
        f.write(reinterpret_cast<const char*>(interleaved.data()), bytes);
        return static_cast<bool>(f);
    }
}

int main(int argc, char** argv)
{
    if (argc != 4)
    {
        std::fprintf(stderr, "render_model <stimulus.f32> <takes.csv> <zielordner>\n");
        return 1;
    }

    std::ifstream file(argv[1], std::ios::binary | std::ios::ate);
    if (! file)
    {
        std::fprintf(stderr, "%s fehlt, zuerst stimulus.py starten\n", argv[1]);
        return 1;
    }
    std::vector<float> in(static_cast<size_t>(file.tellg()) / 4);
    file.seekg(0);
    file.read(reinterpret_cast<char*>(in.data()), static_cast<std::streamsize>(in.size() * 4));

    const auto takes = readTakes(argv[2]);
    const std::filesystem::path out(argv[3]);
    std::filesystem::create_directories(out);

    std::atomic<size_t> next { 0 };
    std::atomic<int> failed { 0 };
    const auto work = [&] {
        for (size_t i; (i = next++) < takes.size();)
        {
            PedalCore pedal(std::make_unique<ReverseModel>());
            pedal.setSettings(takes[i].settings);
            pedal.prepare(sr);
            std::vector<float> y(in.size() * 2);
            for (size_t n = 0; n < in.size(); ++n)
            {
                y[2 * n] = takes[i].cable ? in[n] : pedal.process({ in[n], in[n] }).l;
                y[2 * n + 1] = in[n];
            }
            if (! writeWav(out / (takes[i].id + ".wav"), y))
                ++failed;
        }
    };
    // Die Haelfte der Kerne, damit der Rechner benutzbar bleibt.
    std::vector<std::thread> pool;
    for (unsigned n = std::max(1u, std::thread::hardware_concurrency() / 2); n > 0; --n)
        pool.emplace_back(work);
    for (auto& t : pool)
        t.join();

    std::printf("%zu Takes nach %s\n", takes.size(), argv[3]);
    return failed == 0 ? 0 : 1;
}
