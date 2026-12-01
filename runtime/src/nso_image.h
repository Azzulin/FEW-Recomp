// One ExeFS module as the loader lays it out in memory (segments decompressed at their load offsets, the rest zero),
// read from the selected game. The pipeline catalog finds compute shaders here: Fire Emblem Warriors keeps them in
// its main executable. Offsets in the image are addresses minus the module's load base.
#pragma once
#include <vector>

#include "hwder/cpu.h"

// False when the module cannot be read or is not a valid NSO. Works before the modules are loaded.
bool hw_nso_image(const char* name, std::vector<u8>& image);
