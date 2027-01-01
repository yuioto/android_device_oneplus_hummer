# SPDX-License-Identifier: Apache-2.0
# ABL requires a separate explicit choice, even when its local image is present.
ifneq ($(filter abl,$(AB_OTA_PARTITIONS)),)
$(error Remove abl from the generated firmware list)
endif
ifeq ($(HUMMER_INCLUDE_STOCK_ABL),true)
AB_OTA_PARTITIONS += abl
endif
