from clinic_agent.telephony import CallerInfo, caller_info


def test_reads_caller_and_dialled_numbers():
    attributes = {"sip.phoneNumber": "+923001234567", "sip.trunkPhoneNumber": "+14155550100"}

    assert caller_info(attributes) == CallerInfo(
        from_number="+923001234567", to_number="+14155550100"
    )


def test_hidden_caller_number_is_none():
    assert caller_info({"sip.trunkPhoneNumber": "+14155550100"}).from_number is None


def test_empty_values_are_none():
    assert caller_info({"sip.phoneNumber": "", "sip.trunkPhoneNumber": ""}) == CallerInfo(
        from_number=None, to_number=None
    )


def test_no_attributes_means_unknown_caller():
    assert caller_info({}) == CallerInfo(from_number=None, to_number=None)
